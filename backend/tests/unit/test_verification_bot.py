"""The bot graph and the target -> JSON Patch conversion. Gemini is replaced by canned replies."""

import copy
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.agents.verification_bot import nodes
from app.agents.verification_bot.convert import RAW_TEXT_KEPT, ConversionError, to_patch
from app.agents.verification_bot.graph import propose_changes
from app.agents.verification_bot.schemas import BotInterpretation, BotOperation
from app.services.verification.patching import apply_operations
from tests.fakes import sample_extraction


def op(kind, section, item_id=None, field=None, value=None, **slots):
    """BotOperation with the value slot picked from the Python type."""
    if value is not None:
        name, slot = {bool: ("boolean", "bool_value"), int: ("number", "number_value"),
                      float: ("number", "number_value"), str: ("string", "string_value")}[type(value)]
        slots = {"value_kind": name, slot: value}
    return BotOperation(op=kind, section=section, item_id=item_id, field=field, **slots)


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


# ── graph and nodes ──────────────────────────────────────────────────────────
def reply(*operations):
    return BotInterpretation(status="proposed", operations=list(operations))


def state(*operations):
    return {"draft": sample_extraction(), "instruction": "do it", "interpretation": reply(*operations)}


@pytest.mark.parametrize("operations", [
    [op("replace", "dimensions", "d99", "value", 1)],      # conversion
    [op("replace", "dimensions", "d1", "value", "25")],    # wrong type
    [op("replace", "dimensions", "d1", "value", 20)],      # no change
    [],
])
def test_every_failure_asks_and_logs_the_raw_output(operations, caplog):
    attempt = state(*operations)
    attempt["interpretation"].with_raw_output('{"raw":"as received"}')
    with caplog.at_level(logging.WARNING, logger=nodes.__name__):
        result = nodes.validate_ops(attempt)
    assert result["question"] and "operations" not in result
    assert caplog.records[-1].raw_output == '{"raw":"as received"}'


def test_schema_failure_names_the_field():
    result = nodes.validate_ops(state(op("replace", "dimensions", "d1", "value", "big")))
    assert "/dimensions/0/value" in result["question"]


async def run(interpretation, draft=None):
    draft = draft or sample_extraction()
    interpret = AsyncMock(return_value=interpretation)
    result = await propose_changes(instruction="do it", revision=3,
                                   load_draft=AsyncMock(return_value=draft), interpret=interpret)
    return result, draft, interpret


async def test_graph_builds_a_diff_without_touching_the_draft():
    original = sample_extraction()
    result, draft, _ = await run(reply(
        op("replace", "dimensions", "d1", "value", 25),
        op("remove", "notes", "n2"),
        op("add", "unclassified", **as_json('{"raw_text":"?","source":"notes_area"}')),
        op("replace", "dimensions", "d1", "is_basic", True),
    ))
    assert result.status == "proposed" and result.based_on_revision == 3
    assert [(c.before, c.after) for c in result.changes] == [
        (20, 25),
        (original["notes"][1], None),
        (None, {"raw_text": "?", "source": "notes_area"}),
        (None, True),
    ]
    assert draft == original


async def test_graph_passes_a_clarification_through():
    result, _, _ = await run(BotInterpretation(status="clarification_needed",
                                               question="Which diameter?"))
    assert result.status == "clarification_needed" and result.question == "Which diameter?"


def test_draft_is_described_by_item_id_without_paths():
    text = nodes.describe_draft(sample_extraction())
    assert "section=dimensions  item_id=d2  " in text
    assert "section=metadata  item_id=metadata-1  " in text
    assert "/dimensions" not in text and '"id"' not in text


async def test_gemini_interpret_uses_structured_output():
    response = SimpleNamespace(text='{"status":"clarification_needed","question":"q"}')
    with patch.object(nodes.gemini_extractor, "generate",
                      AsyncMock(return_value=(response, "m"))) as generate:
        result = await nodes.gemini_interpret("change it", sample_extraction())
    assert result.question == "q" and result.raw_output == response.text
    assert generate.await_args.kwargs["schema"] is BotInterpretation
    assert "item_id=d1" in generate.await_args.args[0][0]


async def test_reply_off_schema_becomes_a_question_and_is_logged(caplog):
    response = SimpleNamespace(text="sure, done!")
    with patch.object(nodes.gemini_extractor, "generate",
                      AsyncMock(return_value=(response, "m"))), \
            caplog.at_level(logging.WARNING, logger=nodes.__name__):
        result = await nodes.gemini_interpret("x", copy.deepcopy(sample_extraction()))
    assert result.status == "clarification_needed"
    assert caplog.records[-1].raw_output == "sure, done!"


def test_prompt_lists_item_schemas_without_ids():
    prompt = nodes.load_prompt()
    assert '"dimensions":{' in prompt and '"id":{' not in prompt


def test_gemini_accepts_the_reply_schema_shape():
    schema = BotInterpretation.model_json_schema()
    assert "additionalProperties" not in str(schema) and "_raw_output" not in str(schema)
