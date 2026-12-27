"""
Turns a proposal's targets (section, item id, field) into JSON Patch operations.
Pure code: list indexes come from the draft here, never from the model.
"""

import json
import re
from typing import Any, Literal, get_args

from pydantic import BaseModel, Field

from app.core.logging import get_logger
from app.schemas.extraction import LIST_SECTIONS, ExtractionResult
from app.schemas.verification import PatchOperation

logger = get_logger(__name__)

# Field names of each section's items, taken from the extraction schema
ITEM_FIELDS: dict[str, frozenset[str]] = {
    section: frozenset(get_args(ExtractionResult.model_fields[section].annotation)[0].model_fields)
    for section in LIST_SECTIONS
}
# Sections whose raw_text IS the content, so editing the item means editing raw_text
TEXT_SECTIONS = frozenset({"metadata", "notes", "unclassified"})
# Elsewhere raw_text is the callout as read from the drawing: only on explicit request
_ASKS_FOR_TEXT = re.compile(r"\braw[ _-]?text\b|\btext\b|\bwording\b", re.IGNORECASE)
ValueKind = Literal["number", "string", "boolean", "null", "json"]


class ItemOperation(BaseModel):
    """One change, named by section, item id and field: never by a list index."""

    op: Literal["add", "replace", "remove"]
    section: Literal[LIST_SECTIONS]
    item_id: str | None = None  # None: a new item
    field: str | None = None  # None: add or remove a whole item
    value_kind: ValueKind | None = None  # which value slot is used
    number_value: float | None = None
    string_value: str | None = None
    bool_value: bool | None = None
    json_value: str | None = Field(None, description="For lists and for a whole new item")


RAW_TEXT_KEPT = ("I keep the original callout text (raw_text) unless you ask me to change it. "
                 "If you want that, say what the text should be.")


class ConversionError(Exception):
    """The operations can't be turned into a patch; `question` goes to the reviewer."""

    def __init__(self, question: str):
        super().__init__(question)
        self.question = question


def item_keys(section: str, items: list) -> list[str]:
    """
    The item_id of each item, in list order. Items of metadata and unclassified have
    no id in the schema, so they get a handle that exists only for the assistant.
    """
    if "id" in ITEM_FIELDS[section]:
        return [item.get("id") for item in items]
    return [f"{section}-{number}" for number in range(1, len(items) + 1)]


def _value(op: ItemOperation) -> Any:
    target = f"{op.section} {op.item_id or '(new item)'} {op.field or ''}".strip()
    if op.value_kind == "null":
        return None
    if op.value_kind == "number" and op.number_value is not None:
        number = op.number_value
        return int(number) if number.is_integer() else number
    if op.value_kind == "string" and op.string_value is not None:
        return op.string_value
    if op.value_kind == "boolean" and op.bool_value is not None:
        return op.bool_value
    if op.value_kind == "json" and op.json_value is not None:
        try:
            return json.loads(op.json_value)
        except ValueError:
            pass
    raise ConversionError(f"I couldn't read the new value for {target}. What should it be?")


def to_patch(draft: dict, operations: list[ItemOperation],
             instruction: str) -> list[PatchOperation]:
    """
    Convert in order, tracking how earlier operations move items, so each index is
    right at the moment its operation is applied. Raises ConversionError.
    """
    items = {s: [dict(item) for item in draft.get(s) or []] for s in LIST_SECTIONS}
    keys = {s: item_keys(s, items[s]) for s in LIST_SECTIONS}
    asks_for_text = bool(_ASKS_FOR_TEXT.search(instruction))
    patch: list[PatchOperation] = []
    kept_raw_text = False

    for op in operations:
        section, field = op.section, (op.field or "").strip() or None

        if op.op == "add" and field is None:  # a new item
            value = _value(op)
            if not isinstance(value, dict):
                raise ConversionError(f"What are the details of the new item in {section}?")
            # the backend assigns ids: a model-chosen one could reuse an old one
            value = {k: v for k, v in value.items() if k != "id"}
            patch.append(PatchOperation(op="add", path=f"/{section}/-", value=value))
            items[section].append(value)
            keys[section].append(None)  # not addressable until the patch is accepted
            continue

        if not op.item_id:
            raise ConversionError(f"Which item in {section} do you mean?")
        matches = [i for i, key in enumerate(keys[section]) if key == op.item_id]
        if not matches:
            raise ConversionError(f"There is no item {op.item_id} in {section}.")
        if len(matches) > 1:
            raise ConversionError(
                f"More than one item in {section} has the id {op.item_id}, "
                "so I can't tell which one you mean. Please edit it by hand.")
        index = matches[0]

        if field is None:
            if op.op != "remove":
                raise ConversionError(f"Which field of {op.item_id} should change?")
            patch.append(PatchOperation(op="remove", path=f"/{section}/{index}"))
            del items[section][index], keys[section][index]
            continue

        if field == "id" or field not in ITEM_FIELDS[section]:
            allowed = ", ".join(sorted(ITEM_FIELDS[section] - {"id", "box_2d"}))
            raise ConversionError(
                f"I can't change '{field}' on {section} items. Editable fields: {allowed}.")
        if field == "raw_text" and section not in TEXT_SECTIONS and not asks_for_text:
            logger.warning("The assistant tried to change raw_text without being asked; ignored",
                           extra={"section": section, "item_id": op.item_id})
            kept_raw_text = True
            continue

        item, path = items[section][index], f"/{section}/{index}/{field}"
        if op.op == "remove":
            if field not in item:
                raise ConversionError(f"{op.item_id} has no {field} to remove.")
            patch.append(PatchOperation(op="remove", path=path))
            del item[field]
        else:  # setting a field: JSON Patch calls it add when the item lacks it
            value = _value(op)
            kind = "replace" if field in item else "add"
            patch.append(PatchOperation(op=kind, path=path, value=value))
            item[field] = value

    if not patch and kept_raw_text:
        raise ConversionError(RAW_TEXT_KEPT)
    return patch
