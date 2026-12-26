"""
The Verify page's one editing lookup. It builds a proposal and tries it on a copy of the draft
with the same function a hand edit uses; nothing is saved. Targets are named by section, item
id and field (never a list index), and turned into JSON Patch by the verification bot's
converter, so its rules hold: the original drawing text is kept unless the user asks to change
it, and an unclear target is refused.
"""

import copy
import json
import re
from dataclasses import dataclass, field
from typing import get_args

import jsonpatch
import jsonpointer
from pydantic import ValidationError

from app.agents.verification_bot.convert import (
    ITEM_FIELDS,
    ConversionError,
    item_keys,
    to_patch,
)
from app.agents.verification_bot.schemas import BotOperation
from app.core.config import settings
from app.core.errors import AppError
from app.schemas.assistant import Proposal, ProposedChange
from app.schemas.extraction import LIST_SECTIONS, VerifiedDocument
from app.schemas.verification import PatchOperation
from app.services.assistant.core import Fact, Found, Lookup
from app.services.verification import gate
from app.services.verification.patching import apply_operations

ACTIONS = ("set", "clear", "add", "delete")
# the user saying they looked at the drawing: only then may a GD&T symbol be marked checked
SAYS_CHECKED = re.compile(r"\b(checked|verified|looked|seen|dekh\w*)\b", re.IGNORECASE)


@dataclass
class Shown:
    proposal: Proposal
    lines: list[str] = field(default_factory=list)


def _takes_text(section: str, name: str) -> bool:
    """Whether the field holds text: then a value such as "304" stays text."""
    item = get_args(VerifiedDocument.model_fields[section].annotation)[0]
    annotation = item.model_fields[name].annotation
    kinds = [a for a in get_args(annotation) if a is not type(None)] or [annotation]
    return all(k is str or isinstance(k, str) or str(k).startswith("typing.Literal") for k in kinds)


def _operation(change: dict) -> BotOperation:
    action = change.get("action")
    section = change.get("section")
    name = str(change.get("field") or "").strip() or None
    item_id = str(change.get("item_id") or "").strip() or None
    if action not in ACTIONS:
        raise ConversionError(f"action must be one of {', '.join(ACTIONS)}")
    if section not in LIST_SECTIONS:
        raise ConversionError(f"section must be one of {', '.join(LIST_SECTIONS)}")
    target = {"section": section, "item_id": item_id, "field": name}
    if action == "delete":
        return BotOperation(op="remove", **{**target, "field": None})
    if action == "clear":
        if name is None:
            raise ConversionError("Which field should be cleared?")
        return BotOperation(op="remove", **target)
    value = change.get("value")
    if value is None:
        raise ConversionError("What should the new value be?")
    text = value if isinstance(value, str) else json.dumps(value)
    if action == "add":
        try:
            item = json.loads(text)
        except ValueError:
            item = None
        if not isinstance(item, dict):
            raise ConversionError("A new item is given as a JSON object in value.")
        if "source" in ITEM_FIELDS[section]:
            item.setdefault("source", "drawing_area")
        return BotOperation(op="add", section=section, value_kind="json",
                            json_value=json.dumps(item))  # fmt: skip
    if name is None:
        raise ConversionError("Which field should change?")
    if name in ITEM_FIELDS[section] and _takes_text(section, name):
        return BotOperation(op="replace", value_kind="string", string_value=text, **target)
    try:
        json.loads(text)
    except ValueError:
        return BotOperation(op="replace", value_kind="string", string_value=text, **target)
    return BotOperation(op="replace", value_kind="json", json_value=text, **target)


def _shown(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return ", ".join(_shown(v) or "" for v in value) or "none"
    if isinstance(value, dict):
        return "; ".join(f"{k.replace('_', ' ')} {_shown(v)}" for k, v in value.items()
                         if k not in ("id", "box_2d") and v is not None)  # fmt: skip
    return str(value)


def changes_of(doc: dict, operations: list[dict]) -> list[ProposedChange]:
    """Old and new for each operation, in the order they are applied."""
    out = []
    for op in operations:
        pointer = jsonpointer.JsonPointer(op["path"])
        section, index, *rest = pointer.parts
        parent = jsonpointer.JsonPointer.from_parts(pointer.parts[:-1]).resolve(doc)
        inserting = op["op"] == "add" and isinstance(parent, list)
        before = None if inserting else copy.deepcopy(pointer.resolve(doc, None))
        if inserting:
            label, key = f"new item in {section.replace('_', ' ')}", None
        else:
            keys = item_keys(section, doc.get(section) or [])
            label = str(keys[int(index)])
            label += f" \u00b7 {'/'.join(rest).replace('_', ' ')}" if rest else " (whole item)"
            key = f"{section}/{index}"
        out.append(ProposedChange(label=label, before=_shown(before),
                                  after=_shown(op.get("value")), key=key))  # fmt: skip
        doc = jsonpatch.apply_patch(doc, [copy.deepcopy(op)])
    return out


def _problems(doc: dict) -> list[str]:
    empty = [f'The section "{n}" is empty.'
             for n in gate.missing_fields(doc, settings.REQUIRED_FIELDS)]  # fmt: skip
    return empty + [c.message for c in gate.blocking_checks(doc)]


def propose_lookup(doc: dict, *, confirmed: bool, revision: int, message: str) -> Lookup:
    """A lookup for one message. A second call adds to the first one's changes, so a message
    has one proposal."""
    asked: list[BotOperation] = []

    async def propose(args: dict) -> Found:
        if confirmed:
            raise AppError(409, "CONFIRMED", "This verification is confirmed and read-only, so "
                           'nothing can be proposed. Press "Edit verified data" first.')  # fmt: skip
        changes = args.get("changes")
        if not isinstance(changes, list) or not changes:
            return Found(error="changes must be a list with at least one change")
        try:
            new = [_operation(c) for c in changes if isinstance(c, dict)]
            if any(o.field == "symbol_checked" for o in new) and not SAYS_CHECKED.search(message):
                raise ConversionError(
                    "A GD&T symbol is marked as checked only when the user says they checked it "
                    "on the drawing."
                )
            operations: list[PatchOperation] = to_patch(doc, asked + new, message)
            new_doc, resolved = apply_operations(doc, operations)
        except ConversionError as exc:
            return Found(error=exc.question)
        except ValidationError:
            return Found(error="A change could not be read. Name the section, item and field.")
        except AppError as exc:
            problems = "; ".join(f"{e['path']}: {e['problem']}"
                                 for e in (exc.details or {}).get("errors", [])[:3])  # fmt: skip
            return Found(error=f"That change is not valid ({problems or exc.message}).")
        if new_doc == doc:
            return Found(error="That would not change anything.")
        asked.extend(new)
        rows = changes_of(doc, resolved)
        facts = [Fact(
            f"Proposed, not saved: {r.label}: from {r.before or 'nothing'} to "
            f"{r.after or 'removed'}."
        ) for r in rows]  # fmt: skip
        before, after = _problems(doc), _problems(new_doc)
        count = len(rows)
        lines = [f"Proposed {count} change{'s' if count > 1 else ''}. Nothing changes until you "
                 "accept."]  # fmt: skip
        lines.append(f"After accepting, {len(after)} problem(s) would block confirming "
                     f"(now {len(before)}).")  # fmt: skip
        lines += [f"New problem it would cause: {p}" for p in after if p not in before]
        facts += [Fact(line) for line in lines]
        proposal = Proposal(
            operations=[PatchOperation(**op) for op in resolved],
            changes=rows,
            based_on_revision=revision,
        )
        return Found(facts, payload=Shown(proposal, lines))

    fields = "; ".join(
        f"{s}: {', '.join(sorted(ITEM_FIELDS[s] - {'id', 'box_2d', 'recheck_symbol'}))}"
        for s in LIST_SECTIONS
    )
    return Lookup(
        "propose_changes",
        "Propose changes to the data for the user to accept (nothing is saved). Put every "
        "change in one call. set: one field of an item (value). clear: empty an optional "
        "field. add: a new item (value is a JSON object with its fields, without id; put the "
        f"user's wording in raw_text). delete: a whole item. Fields by section: {fields}.",
        {
            "type": "object",
            "properties": {
                "changes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": list(ACTIONS)},
                            "section": {"type": "string", "enum": list(LIST_SECTIONS)},
                            "item_id": {"type": "string", "description": "Not for add"},
                            "field": {"type": "string", "description": "For set and clear"},
                            "value": {"type": "string", "description": "For set and add"},
                        },
                        "required": ["action", "section"],
                    },
                }
            },
            "required": ["changes"],
        },
        propose,
        lambda a: "a proposed change",
    )
