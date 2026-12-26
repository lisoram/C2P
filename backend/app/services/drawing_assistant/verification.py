"""
The Verify page's lookups. They read one draft (the data on screen) and nothing else: no
database, no write. What blocks confirming is worked out by the same gate the page uses.
"""

from dataclasses import dataclass

from app.core.config import settings
from app.core.errors import AppError
from app.schemas.extraction import LIST_SECTIONS
from app.services.drawing_assistant.convert import ITEM_FIELDS, item_keys
from app.services.assistant.core import Fact, Found, Lookup
from app.services.drawing_assistant.terms import EXPLAIN_TERM
from app.services.verification import gate

ITEMS_LISTED = 40  # find_items shows at most this many
HIDDEN = ("id", "box_2d")
NAMES = {"raw_text": "drawing text", "recheck_symbol": "second reading of the symbol",
         "feature_ref": "belongs to feature", "dimension_ref": "belongs to dimension"}  # fmt: skip
REFS = ("feature_ref", "dimension_ref")


@dataclass(frozen=True)
class Draft:
    """The verification data on screen."""

    doc: dict  # verified_json
    confirmed: bool
    confirmed_version: int | None = None


@dataclass(frozen=True)
class Item:
    key: str
    section: str
    data: dict


def items_of(doc: dict) -> list[Item]:
    out = []
    for section in LIST_SECTIONS:
        rows = doc.get(section) or []
        out += [Item(str(k), section, row)
                for k, row in zip(item_keys(section, rows), rows, strict=True)]  # fmt: skip
    return out


def known_ids(doc: dict) -> set[str]:
    return {i.key for i in items_of(doc)}


def _value(value) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(_value(v) for v in value) or "none"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, str):
        return " ".join(value.split())
    return str(value)


def _words(name: str) -> str:
    return NAMES.get(name, name.replace("_", " "))


def item_line(item: Item) -> str:
    """Everything stored for the item, in one line. The drawing text is quoted: it is data."""
    parts = []
    for name, value in item.data.items():
        if name in HIDDEN or value is None:
            continue
        shown = f'"{_value(value)}"' if name == "raw_text" else _value(value)
        parts.append(f"{_words(name)} {shown}")
    return f"{item.key} ({item.section.replace('_', ' ')}): {'; '.join(parts)}."


def _not_given(item: Item) -> str | None:
    """The fields the data does not have, so the answer can say so."""
    empty = sorted(
        ITEM_FIELDS[item.section]
        - {"id", "box_2d", "recheck_symbol", "symbol_checked"}
        - {k for k, v in item.data.items() if v is not None}
    )
    if not empty:
        return None
    return f"Not given in the data for {item.key}: {', '.join(map(_words, empty))}."


def _units(doc: dict) -> str:
    note = next((m for m in doc.get("metadata") or [] if m.get("key") == "units"), None)
    used = sorted({str(d["unit"]) for d in doc.get("dimensions") or [] if d.get("unit")})
    said = f'The drawing\'s units note reads "{note.get("raw_text")}".' if note else (
        "The data has no units note."
    )
    return said + (f" The dimensions use: {', '.join(used)}." if used else "")


def verification_lookups(draft: Draft) -> list[Lookup]:
    doc = draft.doc
    items = items_of(doc)
    missing = [] if draft.confirmed else gate.missing_fields(doc, settings.REQUIRED_FIELDS)
    review = gate.review_checks(doc)
    blocking = [] if draft.confirmed else [c for c in review if c.blocking]

    def state() -> list[Fact]:
        if draft.confirmed:
            return [Fact(
                f"This verification is confirmed (version {draft.confirmed_version}) and "
                'read-only. To change it, press "Edit verified data".'
            )]  # fmt: skip
        out = [Fact("This data is a draft: not confirmed.")]
        if draft.confirmed_version:
            out = [Fact(
                f"This data is being edited again; version {draft.confirmed_version} stays the "
                "valid one until the edits are confirmed."
            )]  # fmt: skip
        return out

    async def overview(args: dict) -> Found:
        facts = state() + [Fact(_units(doc))]
        counts = [f"{s.replace('_', ' ')} {len(doc.get(s) or [])}"
                  for s in LIST_SECTIONS if doc.get(s)]  # fmt: skip
        facts.append(Fact(f"Items by section: {', '.join(counts) or 'none'}."))
        if not draft.confirmed:
            facts.append(Fact(f"Problems that block confirming: {len(missing) + len(blocking)}."))
        return Found(facts)

    async def blockers(args: dict) -> Found:
        facts = state()
        for name in missing:
            facts.append(Fact(f'The section "{name}" is empty; it is needed before confirming.'))
        for c in blocking:
            facts.append(Fact(
                f"Blocks confirming{f' ({c.item_id})' if c.item_id else ''}: {c.message}",
                c.item_id,
            ))  # fmt: skip
        if not draft.confirmed and not missing and not blocking:
            facts.append(Fact("Nothing blocks confirming."))
        for c in review:
            if not c.blocking:
                facts.append(Fact(
                    f"Worth checking, does not block{f' ({c.item_id})' if c.item_id else ''}: "
                    f"{c.message}", c.item_id,
                ))  # fmt: skip
        facts += [Fact(w.message, w.item_id) for w in gate.dangling_references(doc)]
        return Found(facts)

    async def find_items(args: dict) -> Found:
        section = str(args.get("section") or "").strip() or None
        if section is not None and section not in LIST_SECTIONS:
            return Found(error=f"section must be one of {', '.join(LIST_SECTIONS)}")
        words = str(args.get("contains") or "").strip().lower()
        found = [i for i in items
                 if (section is None or i.section == section)
                 and (not words or words in item_line(i).lower())]  # fmt: skip
        if not found:
            return Found([Fact("No item of this drawing's data matches.")])
        facts = [Fact(item_line(i), i.key) for i in found[:ITEMS_LISTED]]
        if len(found) > ITEMS_LISTED:
            facts.append(Fact(f"{len(found) - ITEMS_LISTED} more items match and are not listed; "
                              "name a section or a word to narrow it."))  # fmt: skip
        return Found(facts)

    async def get_item(args: dict) -> Found:
        wanted = str(args.get("item_id") or "").strip()
        matches = [i for i in items if i.key.lower() == wanted.lower()]
        if not matches:
            raise AppError(404, "ITEM_NOT_FOUND", f"There is no item {wanted[:40]} in this data.")
        facts: list[Fact] = []
        for item in matches:  # a repeated id: every item with it
            key = item.key
            facts.append(Fact(item_line(item), key))
            if (line := _not_given(item)) is not None:
                facts.append(Fact(line, key))
            facts += [Fact(f"Check on {key}{' (blocks confirming)' if c.blocking else ''}: "
                           f"{c.message}", key)
                      for c in review if c.item_id == key]  # fmt: skip
            refs = {item.data.get(r) for r in REFS} - {None}
            facts += [Fact(f"Linked to {key}: {item_line(other)}", other.key)
                      for other in items
                      if other.key != key
                      and (other.key in refs
                           or key in (other.data.get(r) for r in REFS))]  # fmt: skip
        if len(matches) > 1:
            facts.append(Fact(f"More than one item has the id {matches[0].key}."))
        return Found(facts)

    return [
        Lookup("overview", "The drawing's verification: confirmed or draft, units, how many "
               "items each section has, how many problems block confirming.",
               {"type": "object", "properties": {}}, overview, lambda a: "the overview"),
        Lookup("blockers", "What blocks confirming and why, what is only worth checking, and "
               "links that point to nothing.",
               {"type": "object", "properties": {}}, blockers,
               lambda a: "what blocks confirming"),
        Lookup("find_items", "The items of the data, all or those of one section or containing "
               "a word, each with every value stored for it.",
               {"type": "object", "properties": {
                   "section": {"type": "string", "enum": list(LIST_SECTIONS)},
                   "contains": {"type": "string", "description": "Words to look for"}}},
               find_items, lambda a: a.get("section") or a.get("contains") or "the items"),
        Lookup("get_item", "One item by its id (e.g. d3): its values, what is not given, the "
               "checks on it and the items linked to it.",
               {"type": "object", "properties": {"item_id": {"type": "string"}},
                "required": ["item_id"]},
               get_item, lambda a: str(a.get("item_id", ""))[:40]),
        EXPLAIN_TERM,
    ]  # fmt: skip
