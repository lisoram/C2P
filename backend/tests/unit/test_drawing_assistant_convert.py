"""The assistant's target -> JSON Patch conversion (drawing_assistant/convert.py)."""

import pytest

from app.services.drawing_assistant.convert import (
    RAW_TEXT_KEPT,
    ConversionError,
    ItemOperation,
    to_patch,
)
from app.services.verification.patching import apply_operations
from tests.fakes import sample_extraction


def op(kind, section, item_id=None, field=None, value=None, **slots):
    """ItemOperation with the value slot picked from the Python type."""
    if value is not None:
        name, slot = {bool: ("boolean", "bool_value"), int: ("number", "number_value"),
                      float: ("number", "number_value"), str: ("string", "string_value")}[type(value)]
        slots = {"value_kind": name, slot: value}
    return ItemOperation(op=kind, section=section, item_id=item_id, field=field, **slots)


def as_json(text):
    return {"value_kind": "json", "json_value": text}


def convert(*operations, instruction="do it", draft=None):
    return to_patch(draft or sample_extraction(), list(operations), instruction)


def paths(patch_ops):
    return [(p.op, p.path) for p in patch_ops]


def question(*operations, **kwargs):
    with pytest.raises(ConversionError) as caught:
        convert(*operations, **kwargs)
    return caught.value.question


# ── item_id -> index ─────────────────────────────────────────────────────────
def test_item_id_becomes_the_index_in_the_draft():
    result = convert(op("replace", "dimensions", "d2", "value", 35))
    assert paths(result) == [("replace", "/dimensions/1/value")] and result[0].value == 35
    assert isinstance(result[0].value, int)


def test_index_follows_the_draft_order_not_the_id_number():
    draft = sample_extraction()
    draft["dimensions"].reverse()
    assert paths(convert(op("replace", "dimensions", "d2", "value", 3), draft=draft)) == [
        ("replace", "/dimensions/0/value")]


@pytest.mark.parametrize("order", [("n1", "n2"), ("n2", "n1")])
def test_removals_are_right_in_any_order(order):
    result = convert(*[op("remove", "notes", item_id) for item_id in order])
    new_doc, _ = apply_operations(sample_extraction(), result)
    assert new_doc["notes"] == []


def test_edit_after_a_removal_hits_the_shifted_item():
    result = convert(op("remove", "dimensions", "d1"), op("replace", "dimensions", "d2", "value", 9))
    new_doc, _ = apply_operations(sample_extraction(), result)
    assert [(d["id"], d["value"]) for d in new_doc["dimensions"]] == [("d2", 9)]


def test_sections_without_ids_use_handles():
    assert paths(convert(op("replace", "metadata", "metadata-1", "raw_text", "IN INCHES"))) == [
        ("replace", "/metadata/0/raw_text")]


def test_unknown_item_id_is_named():
    assert question(op("replace", "dimensions", "d99", "value", 1)) == (
        "There is no item d99 in dimensions.")


def test_id_from_another_section_is_unknown():
    assert question(op("remove", "notes", "d1")) == "There is no item d1 in notes."


def test_removed_item_is_gone_for_later_operations():
    assert "no item n1" in question(op("remove", "notes", "n1"), op("remove", "notes", "n1"))


def test_duplicate_id_is_ambiguous():
    draft = sample_extraction()
    draft["notes"][1]["id"] = "n1"
    assert "More than one item" in question(op("remove", "notes", "n1"), draft=draft)


@pytest.mark.parametrize("operation, expected", [
    (op("replace", "dimensions", None, "value", 1), "Which item"),
    (op("replace", "dimensions", "d1"), "Which field"),
    (op("replace", "dimensions", "d1", "diameter", 1), "can't change 'diameter'"),
    (op("replace", "dimensions", "d1", "id", "d7"), "can't change 'id'"),
    (op("replace", "dimensions", "d1", "value"), "couldn't read the new value"),
    (op("replace", "dimensions", "d1", "value", value_kind="number"), "couldn't read"),
    (op("replace", "gdt", "g1", "datums", **as_json("A, B")), "couldn't read"),
    (op("remove", "dimensions", "d1", "is_basic"), "no is_basic to remove"),
    (op("add", "notes", **as_json('"DEBURR"')), "details of the new item"),
])
def test_unusable_operations_ask_a_specific_question(operation, expected):
    assert expected in question(operation)


def test_value_slots_and_optional_fields():
    result = convert(
        op("replace", "dimensions", "d1", "is_basic", True),         # d1 lacks it
        op("replace", "dimensions", "d1", "feature_ref", value_kind="null"),
        op("replace", "gdt", "g1", "datums", **as_json('["A","B"]')),
        op("remove", "tolerances", "t1", "dimension_ref"),
    )
    assert [(p.op, p.value) for p in result] == [
        ("add", True), ("replace", None), ("replace", ["A", "B"]), ("remove", None)]


def test_new_item_loses_a_model_chosen_id():
    result = convert(op("add", "notes", **as_json(
        '{"id":"n1","note_type":"general","raw_text":"x","source":"notes_area"}')))
    assert paths(result) == [("add", "/notes/-")] and "id" not in result[0].value


# ── raw_text ─────────────────────────────────────────────────────────────────
VALUE_AND_TEXT = (op("replace", "dimensions", "d1", "value", 35),
                  op("replace", "dimensions", "d1", "raw_text", "Ø35 H7"))


def test_raw_text_is_left_alone_unless_asked():
    assert paths(convert(*VALUE_AND_TEXT, instruction="The diameter 20 should be 35")) == [
        ("replace", "/dimensions/0/value")]


@pytest.mark.parametrize("instruction", [
    "make d1 35 and update the raw_text too", "set d1 to 35, change the text to Ø35 H7"])
def test_raw_text_changes_when_asked(instruction):
    assert len(convert(*VALUE_AND_TEXT, instruction=instruction)) == 2


def test_only_an_unrequested_raw_text_change_explains_itself():
    assert question(VALUE_AND_TEXT[1], instruction="fix d1") == RAW_TEXT_KEPT


def test_note_content_is_editable():
    result = convert(op("replace", "notes", "n1", "raw_text", "DEBURR ALL EDGES"),
                     instruction="n1 should say DEBURR ALL EDGES")
    assert paths(result) == [("replace", "/notes/0/raw_text")]
