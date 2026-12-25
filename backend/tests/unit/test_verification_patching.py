"""JSON Patch application and schema validation."""

import copy

import pytest

from app.core.errors import AppError
from app.schemas.verification import PatchOperation
from app.services.verification.patching import apply_operations
from tests.fakes import sample_extraction


def op(kind, path, *value):
    data = {"op": kind, "path": path}
    if value:
        data["value"] = value[0]
    return PatchOperation(**data)


def rejected(doc, *operations) -> AppError:
    original = copy.deepcopy(doc)
    with pytest.raises(AppError) as caught:
        apply_operations(doc, list(operations))
    assert caught.value.status_code == 422
    assert doc == original  # nothing changed
    return caught.value


def test_replace_add_remove_leave_the_input_alone():
    doc = sample_extraction()
    original = copy.deepcopy(doc)
    new, _ = apply_operations(doc, [
        op("replace", "/dimensions/0/value", 25),
        op("add", "/dimensions/0/is_basic", True),
        op("remove", "/notes/1"),
        op("replace", "/surface_finish", []),
    ])
    assert new["dimensions"][0]["value"] == 25.0
    assert new["dimensions"][0]["is_basic"] is True
    assert [n["id"] for n in new["notes"]] == ["n1"]
    assert new["surface_finish"] == []
    assert doc == original


def test_new_items_get_ids():
    new, resolved = apply_operations(sample_extraction(), [
        op("add", "/notes/-", {"note_type": "general", "raw_text": "A", "source": "notes_area"}),
        op("replace", "/threads", [{"standard": "metric", "nominal_diameter": 6,
                                    "raw_text": "M6", "source": "drawing_area"}]),
    ])
    assert new["notes"][-1]["id"].startswith("n-")
    assert resolved[0]["value"]["id"] == new["notes"][-1]["id"]
    assert new["threads"][0]["id"].startswith("th-")


def test_sections_without_ids_get_none():
    new, _ = apply_operations(sample_extraction(), [
        op("add", "/unclassified/-", {"raw_text": "?", "source": "notes_area"})])
    assert "id" not in new["unclassified"][0]


def test_replaying_resolved_operations_gives_the_same_document():
    first, resolved = apply_operations(sample_extraction(), [
        op("add", "/notes/-", {"note_type": "general", "raw_text": "A", "source": "notes_area"})])
    again, _ = apply_operations(sample_extraction(), [PatchOperation(**o) for o in resolved])
    assert again == first


def test_explicit_null_unsets_an_optional_field():
    new, _ = apply_operations(sample_extraction(),
                              [op("replace", "/dimensions/0/feature_ref", None)])
    assert "feature_ref" not in new["dimensions"][0]


@pytest.mark.parametrize("operation", [
    op("replace", "/p1_check/material", "unreadable"),
    op("replace", "", {}),
    op("replace", "/other", []),
    op("remove", "/dimensions"),
    op("replace", "dimensions/0/value", 1),
    op("replace", "/dimensions/0/value"),          # no value
    op("replace", "/dimensions/9/value", 1),       # no such item
    op("remove", "/dimensions/0/tpi"),             # no such key
    op("add", "/dimensions/9", {}),
])
def test_bad_operations_are_rejected(operation):
    assert rejected(sample_extraction(), operation).code == "INVALID_PATCH"


@pytest.mark.parametrize("operation", [
    op("add", "/dimensions/0/valu", 99),                  # unknown key
    op("add", "/dimensions/0/valu", None),                # unknown key, even when null
    op("replace", "/dimensions/0/value", "25"),           # text where a number belongs
    op("replace", "/dimensions/0/value", None),           # required
    op("add", "/dimensions/0/is_basic", "true"),
    op("add", "/dimensions/0/is_basic", 1),
    op("add", "/gdt/0/box_2d", "garbage"),                # would silently become null
    op("add", "/gdt/0/box_2d", [1.5, 2, 3, 4]),           # would silently be rounded
    op("replace", "/dimensions/0/unit", "cm"),
    op("replace", "/dimensions", "none"),
    op("add", "/notes/-", {"raw_text": "no type", "source": "notes_area"}),
    op("replace", "/dimensions/0/value", float("nan")),
])
def test_schema_violations_are_rejected(operation):
    assert rejected(sample_extraction(), operation).code == "SCHEMA_VALIDATION_FAILED"


def test_all_or_nothing():
    rejected(sample_extraction(), op("replace", "/dimensions/0/value", 30),
             op("replace", "/dimensions/0/unit", "cm"))


def test_new_duplicate_id_is_rejected():
    error = rejected(sample_extraction(), op("replace", "/dimensions/1/id", "d1"))
    assert error.details["duplicate_ids"] == ["d1"]


def test_duplicate_already_in_the_extraction_does_not_block_edits():
    doc = sample_extraction()
    doc["dimensions"][1]["id"] = "d1"
    new, _ = apply_operations(doc, [op("replace", "/dimensions/0/value", 21)])
    assert new["dimensions"][0]["value"] == 21


# ── recheck_symbol is code's copy of the GD&T re-check: never edited ─────────
def _with_read():
    doc = sample_extraction()
    doc["gdt"][0]["recheck_symbol"] = "concentricity"
    return doc


@pytest.mark.parametrize("op", [
    PatchOperation(op="replace", path="/gdt/0/recheck_symbol", value="position"),
    PatchOperation(op="remove", path="/gdt/0/recheck_symbol"),
    PatchOperation(op="add", path="/gdt/1/recheck_symbol", value="flatness"),
    PatchOperation(op="add", path="/gdt/-", value={
        "kind": "frame", "symbol": "flatness", "value": 0.05, "raw_text": "0.05",
        "source": "drawing_area", "recheck_symbol": "flatness"}),
])
def test_the_re_check_read_cannot_be_edited(op):
    with pytest.raises(AppError) as caught:
        apply_operations(_with_read(), [op])
    assert caught.value.code == "SCHEMA_VALIDATION_FAILED"
    assert "recheck_symbol" in caught.value.message


def test_symbol_and_symbol_checked_can_be_edited_and_the_read_stays():
    doc, _ = apply_operations(_with_read(), [
        PatchOperation(op="add", path="/gdt/0/symbol_checked", value="position")])
    assert doc["gdt"][0]["symbol_checked"] == "position"
    assert doc["gdt"][0]["recheck_symbol"] == "concentricity"
    doc, _ = apply_operations(doc, [
        PatchOperation(op="replace", path="/gdt/0/symbol", value="concentricity")])
    assert doc["gdt"][0]["recheck_symbol"] == "concentricity"
    with pytest.raises(AppError):  # not a GD&T symbol
        apply_operations(doc, [PatchOperation(op="add", path="/gdt/0/symbol_checked", value="round")])


def test_a_frame_with_its_read_can_still_be_deleted():
    doc, _ = apply_operations(_with_read(), [PatchOperation(op="remove", path="/gdt/0")])
    assert [g["id"] for g in doc["gdt"]] == ["g2"]


def test_hole_part_is_a_dimension_field():
    doc, _ = apply_operations(sample_extraction(), [
        PatchOperation(op="add", path="/dimensions/0/hole_part", value="hole")])
    assert doc["dimensions"][0]["hole_part"] == "hole"
    with pytest.raises(AppError):
        apply_operations(sample_extraction(), [
            PatchOperation(op="add", path="/dimensions/0/hole_part", value="spotface")])


def test_what_a_dimension_spans_can_be_edited_in_review():
    doc, _ = apply_operations(sample_extraction(), [
        PatchOperation(op="add", path="/dimensions/0/span_from", value="left_end"),
        PatchOperation(op="add", path="/dimensions/0/span_to", value="f1:left")])
    assert (doc["dimensions"][0]["span_from"], doc["dimensions"][0]["span_to"]) == (
        "left_end", "f1:left")
    doc, _ = apply_operations(doc, [PatchOperation(op="remove", path="/dimensions/0/span_to")])
    assert "span_to" not in doc["dimensions"][0] or doc["dimensions"][0]["span_to"] is None


def test_spans_are_verification_only_never_in_geminis_schema():
    from app.schemas.extraction import DimensionItem, ExtractionResult, VerifiedDocument

    assert "span_from" not in DimensionItem.model_fields
    assert "span_from" not in str(ExtractionResult.model_json_schema())
    assert "span_from" in str(VerifiedDocument.model_json_schema())
