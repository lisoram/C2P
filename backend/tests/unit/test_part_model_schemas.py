"""Module 2.5, Step 2: the part model's Pydantic models (pure validation, no database)."""

import uuid

import pytest
from pydantic import ValidationError

from app.schemas.part_model import (
    FEATURE_TYPES,
    PARAM_NAMES,
    REQUIRED_PARAMS,
    Feature,
    GenerateRequest,
    PartFeatures,
    PartModelConfirmRequest,
    PartModelPatchRequest,
    Stock,
    StockSuggestionRequest,
)

CATALOG_ID = str(uuid.uuid4())

# The spec's example, in the agreed vocabulary (tooling feature codes, material codes).
SPEC_EXAMPLE = {
    "material": {
        "material_code": "AL_6061_T6",
        "raw_text": "Aluminium 6061",
        "source_refs": ["material[0]"],
    },
    "bounding_box": {"x": 60, "y": 40, "z": 20, "unit": "mm", "source_refs": ["dimensions[5]"]},
    "features": [
        {
            "id": "F1",
            "type": "HOLE",
            "params": {"diameter": 10, "depth": 25, "through": False, "it_grade": 7, "ra": 1.6},
            "tolerances": [
                {
                    "source_ref": "tolerances[0]",
                    "tol_type": "fit",
                    "fit_code": "H7",
                    "text": "H7",
                    "text_unit": "mm",
                }
            ],
            "surface_finishes": [
                {
                    "source_ref": "surface_finish[0]",
                    "parameter": "Ra",
                    "value": 1.6,
                    "unit": "um",
                    "text": "Ra 1.6",
                    "text_unit": "um",
                }
            ],
            "location": {"face": "top", "note": "20 mm from left edge"},
            "source_refs": ["dimensions[0]", "dimensions[1]", "tolerances[0]", "surface_finish[0]"],
            "confidence": "high",
        },
        {
            "id": "F2",
            "type": "THREADED_HOLE",
            "params": {"thread_designation": "M8x1.25", "depth": 15, "through": False},
            "location": {"face": "front", "note": ""},
            "source_refs": ["threads[0]"],
            "confidence": "medium",
        },
    ],
    "unassigned_facts": ["notes[2]"],
}

SUGGESTED_STOCK = {
    "shape": "block",
    "dimensions": {"x": 66, "y": 46, "z": 26, "unit": "mm"},
    "material_code": "AL_6061_T6",
    "source": "suggested",
    "allowance_per_side_mm": 3,
    "catalog_id": CATALOG_ID,
}


def feature(**changes) -> dict:
    base = {
        "id": "F1",
        "type": "HOLE",
        "params": {"diameter": 10},
        "location": {"face": "top"},
        "source_refs": ["dimensions[0]"],
        "confidence": "high",
    }
    return base | changes


def messages(exc: pytest.ExceptionInfo) -> str:
    return " | ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.value.errors())


# ── the spec example ────────────────────────────────────────────────────────
def test_spec_example_validates_and_round_trips():
    part = PartFeatures.model_validate(SPEC_EXAMPLE)
    assert [f.id for f in part.features] == ["F1", "F2"]
    assert part.features[0].origin == "generated"
    assert part.features[0].location.face_acknowledged is False
    assert PartFeatures.model_validate(part.model_dump()) == part


def test_used_refs_cover_material_bounding_box_and_features():
    part = PartFeatures.model_validate(SPEC_EXAMPLE)
    assert part.used_refs() == {
        "material[0]",
        "dimensions[5]",
        "dimensions[0]",
        "dimensions[1]",
        "tolerances[0]",
        "surface_finish[0]",
        "threads[0]",
    }


def test_an_empty_part_model_is_valid():
    """Generation may find nothing; the confirm gate reports it, validation does not."""
    part = PartFeatures()
    assert part.material.material_code is None
    assert part.bounding_box is None and part.features == [] and part.unassigned_facts == []


# ── vocabularies ────────────────────────────────────────────────────────────
def test_every_feature_type_has_its_required_params_and_they_are_real_params():
    assert set(REQUIRED_PARAMS) == set(FEATURE_TYPES)
    for required in REQUIRED_PARAMS.values():
        assert set(required) <= set(PARAM_NAMES)


@pytest.mark.parametrize("bad", ["hole", "Hole", "fillet", "outer_profile", ""])
def test_feature_type_must_be_a_tooling_code(bad):
    with pytest.raises(ValidationError, match="type"):
        Feature.model_validate(feature(type=bad))


@pytest.mark.parametrize("face", ["top", "bottom", "front", "back", "left", "right", "unknown"])
def test_faces(face):
    assert Feature.model_validate(feature(location={"face": face})).location.face == face


@pytest.mark.parametrize("bad", [{"face": "side"}, {"face": None}, {}, {"face": "top", "x": 1}])
def test_bad_location(bad):
    with pytest.raises(ValidationError, match="location"):
        Feature.model_validate(feature(location=bad))


@pytest.mark.parametrize("bad", ["certain", None, "HIGH"])
def test_confidence(bad):
    with pytest.raises(ValidationError, match="confidence"):
        Feature.model_validate(feature(confidence=bad))


@pytest.mark.parametrize("bad_id", ["F0", "f1", "1", "F01", "FX", ""])
def test_feature_id_form(bad_id):
    with pytest.raises(ValidationError, match="id"):
        Feature.model_validate(feature(id=bad_id))


# ── traceability ────────────────────────────────────────────────────────────
def test_generated_feature_without_source_refs_is_rejected():
    with pytest.raises(ValidationError, match="needs at least one source_ref"):
        Feature.model_validate(feature(source_refs=[]))


def test_user_added_feature_may_have_no_source_refs():
    f = Feature.model_validate(feature(source_refs=[], origin="user"))
    assert f.origin == "user"


@pytest.mark.parametrize(
    "bad_ref",
    [
        "dimensions[x]",
        "dimensions[-1]",
        "dimensions[01]",
        "dimensions",
        "p1_check[0]",
        "foo[1]",
        "dimensions[0] ",
        "Dimensions[0]",
        "/dimensions/0",
    ],
)
def test_source_ref_form(bad_ref):
    with pytest.raises(ValidationError, match="source_refs"):
        Feature.model_validate(feature(source_refs=[bad_ref]))


@pytest.mark.parametrize(
    "ref",
    [
        "metadata[0]",
        "material[0]",
        "notes[3]",
        "features[0]",
        "dimensions[12]",
        "tolerances[0]",
        "gdt[1]",
        "threads[0]",
        "surface_finish[0]",
        "unclassified[0]",
    ],
)
def test_every_list_section_can_be_referenced(ref):
    assert Feature.model_validate(feature(source_refs=[ref])).source_refs == [ref]


def test_a_ref_listed_twice_in_one_feature_is_rejected():
    with pytest.raises(ValidationError, match="listed more than once: dimensions\\[0\\]"):
        Feature.model_validate(feature(source_refs=["dimensions[0]", "dimensions[0]"]))


def test_two_features_may_share_a_fact():
    """e.g. one note or one finish that applies to two holes"""
    part = PartFeatures.model_validate(
        {
            "features": [
                feature(id="F1", source_refs=["notes[0]"]),
                feature(id="F2", source_refs=["notes[0]"]),
            ]
        }
    )
    assert len(part.features) == 2


def test_duplicate_feature_ids_are_rejected():
    with pytest.raises(ValidationError, match="feature id listed more than once: F1"):
        PartFeatures.model_validate({"features": [feature(), feature()]})


def test_a_fact_cannot_be_both_used_and_unassigned():
    with pytest.raises(ValidationError, match="also listed as unassigned: dimensions\\[0\\]"):
        PartFeatures.model_validate(
            {"features": [feature()], "unassigned_facts": ["dimensions[0]", "notes[0]"]}
        )
    with pytest.raises(ValidationError, match="also listed as unassigned: material\\[0\\]"):
        PartFeatures.model_validate(
            {"material": {"source_refs": ["material[0]"]}, "unassigned_facts": ["material[0]"]}
        )


# ── params ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "params",
    [
        {"diameter": 0},
        {"diameter": -1},
        {"angle": 180},
        {"it_grade": 0},
        {"it_grade": 19},
        {"ra": 0},
        {"through": "maybe"},
        {"colour": "red"},
        {"diameter": "ten"},
    ],
)
def test_bad_params_are_rejected(params):
    with pytest.raises(ValidationError, match="params"):
        Feature.model_validate(feature(params=params))


@pytest.mark.parametrize(
    "type_, params, missing",
    [
        ("HOLE", {}, ["diameter"]),
        ("HOLE", {"diameter": 6}, []),
        ("POCKET", {"length": 20}, ["width", "depth"]),
        ("THREADED_HOLE", {"diameter": 8}, ["thread_designation"]),
        ("SURFACE_3D", {}, []),
    ],
)
def test_missing_params_follow_the_tooling_required_attributes(type_, params, missing):
    """Not a validation error: the feature is stored and the missing values are reported."""
    assert Feature.model_validate(feature(type=type_, params=params)).missing_params() == missing


def test_unknown_top_level_feature_fields_are_rejected():
    with pytest.raises(ValidationError, match="extra"):
        Feature.model_validate(feature(colour="red"))


# ── bounding box and material ───────────────────────────────────────────────
@pytest.mark.parametrize(
    "box", [{"x": 0, "y": 1, "z": 1}, {"x": 1, "y": 1}, {"x": 1, "y": 1, "z": 1, "unit": "inch"}]
)
def test_bad_bounding_box(box):
    with pytest.raises(ValidationError, match="bounding_box"):
        PartFeatures.model_validate({"bounding_box": box})


@pytest.mark.parametrize("code", ["aluminium", "Al 6061", "A", "AL-6061"])
def test_material_code_form(code):
    with pytest.raises(ValidationError, match="material_code"):
        PartFeatures.model_validate({"material": {"material_code": code}})


# ── stock ───────────────────────────────────────────────────────────────────
def test_suggested_stock_from_the_spec():
    stock = Stock.model_validate(SUGGESTED_STOCK)
    assert stock.dimensions.model_dump() == {"x": 66, "y": 46, "z": 26, "unit": "mm"}


def test_round_bar_stock():
    stock = Stock.model_validate(
        {
            "shape": "round_bar",
            "dimensions": {"diameter": 40, "length": 150},
            "material_code": "EN8_C40",
            "source": "user",
        }
    )
    assert stock.dimensions.model_dump() == {"diameter": 40, "length": 150, "unit": "mm"}


@pytest.mark.parametrize(
    "shape, dimensions",
    [
        ("round_bar", {"x": 1, "y": 1, "z": 1}),
        ("block", {"diameter": 1, "length": 1}),
        ("plate", {"diameter": 1, "length": 1}),
    ],
)
def test_stock_shape_must_match_its_dimensions(shape, dimensions):
    with pytest.raises(ValidationError, match="needs"):
        Stock.model_validate(SUGGESTED_STOCK | {"shape": shape, "dimensions": dimensions})


@pytest.mark.parametrize(
    "dimensions",
    [
        {"x": 1, "y": 1},
        {"x": 1, "y": 1, "z": 0},
        {"diameter": 1},
        {"x": 1, "y": 1, "z": 1, "diameter": 1},
        {"x": 1, "y": 1, "z": 1, "unit": "inch"},
    ],
)
def test_bad_stock_dimensions(dimensions):
    with pytest.raises(ValidationError, match="dimensions"):
        Stock.model_validate(SUGGESTED_STOCK | {"dimensions": dimensions})


@pytest.mark.parametrize("drop", ["allowance_per_side_mm", "catalog_id"])
def test_suggested_stock_records_where_it_came_from(drop):
    with pytest.raises(ValidationError, match="records its allowance_per_side_mm and catalog_id"):
        Stock.model_validate({k: v for k, v in SUGGESTED_STOCK.items() if k != drop})


def test_user_stock_needs_no_catalog_row():
    stock = Stock.model_validate(
        {
            k: v
            for k, v in SUGGESTED_STOCK.items()
            if k not in ("allowance_per_side_mm", "catalog_id")
        }
        | {"source": "user"}
    )
    assert stock.catalog_id is None


@pytest.mark.parametrize(
    "bad",
    [
        {"source": "gemini"},
        {"shape": "sheet"},
        {"allowance_per_side_mm": -1},
        {"material_code": "steel"},
    ],
)
def test_bad_stock_fields(bad):
    with pytest.raises(ValidationError):
        Stock.model_validate(SUGGESTED_STOCK | bad)


# ── requests ────────────────────────────────────────────────────────────────
def test_generate_request_accepts_only_user_stock():
    with pytest.raises(ValidationError, match="must have source 'user'"):
        GenerateRequest.model_validate({"stock": SUGGESTED_STOCK})
    assert GenerateRequest.model_validate({}).stock is None


@pytest.mark.parametrize("allowance", [-0.5, 51])
def test_allowance_range(allowance):
    with pytest.raises(ValidationError, match="allowance_per_side_mm"):
        StockSuggestionRequest.model_validate({"allowance_per_side_mm": allowance})


def test_patch_request_uses_module_2_operations():
    req = PartModelPatchRequest.model_validate(
        {
            "expected_revision": 3,
            "operations": [{"op": "replace", "path": "/features/0/params/depth", "value": 30}],
        }
    )
    assert req.operations[0].op == "replace"
    with pytest.raises(ValidationError, match="operations"):
        PartModelPatchRequest.model_validate({"expected_revision": 3, "operations": []})
    with pytest.raises(ValidationError, match="op"):
        PartModelPatchRequest.model_validate(
            {"expected_revision": 3, "operations": [{"op": "move", "path": "/stock"}]}
        )


@pytest.mark.parametrize(
    "name, ok", [("  Priya ", True), ("", False), ("   ", False), ("x" * 51, False)]
)
def test_confirmed_by(name, ok):
    if ok:
        assert (
            PartModelConfirmRequest.model_validate({"confirmed_by": name}).confirmed_by
            == name.strip()
        )
    else:
        with pytest.raises(ValidationError, match="confirmed_by"):
            PartModelConfirmRequest.model_validate({"confirmed_by": name})


# ── tolerances and finishes (Part A: no number with an unclear unit) ────────
def test_tolerance_numbers_are_mm_and_the_text_says_its_unit():
    f = Feature.model_validate(
        feature(
            tolerances=[
                {
                    "source_ref": "tolerances[0]",
                    "tol_type": "limits",
                    "upper_mm": 89.535,
                    "lower_mm": 89.51,
                    "text": "3.524-3.525",
                    "text_unit": "inch",
                }
            ]
        )
    )
    assert f.tolerances[0].upper_mm == 89.535 and f.tolerances[0].text_unit == "inch"


@pytest.mark.parametrize(
    "tol",
    [
        {"text": "H7"},  # text_unit missing
        {"text": "H7", "text_unit": "cm"},
        {"text_unit": "mm", "tol_type": "loose"},
        {"text_unit": "mm", "upper": 0.1},  # only *_mm fields exist
        {"text_unit": "mm", "source_ref": "dimensions"},
    ],
)
def test_bad_tolerances(tol):
    with pytest.raises(ValidationError, match="tolerances"):
        Feature.model_validate(feature(tolerances=[tol]))


def test_user_entered_tolerance_has_no_source_ref():
    f = Feature.model_validate(
        feature(
            origin="user",
            source_refs=[],
            tolerances=[
                {"tol_type": "plus_minus", "upper_mm": 0.05, "lower_mm": -0.05, "text_unit": "mm"}
            ],
        )
    )
    assert f.tolerances[0].source_ref is None


@pytest.mark.parametrize(
    "finish, ok",
    [
        ({"parameter": "Ra", "value": 1.6, "unit": "um", "text": "63", "text_unit": "uin"}, True),
        ({"parameter": "N_grade", "value": 7, "unit": None, "text": "N7"}, True),
        ({"parameter": "Ra", "value": 0}, False),
        ({"parameter": "Ra", "value": 1.6, "unit": "uin"}, False),  # values are never in µin
        ({"parameter": "Ra", "value": 1.6, "text_unit": "mm"}, False),
    ],
)
def test_finishes(finish, ok):
    if ok:
        assert Feature.model_validate(feature(surface_finishes=[finish])).surface_finishes
    else:
        with pytest.raises(ValidationError, match="surface_finishes"):
            Feature.model_validate(feature(surface_finishes=[finish]))
