"""Module 2.5, Step 5: the confirm gate (pure, no database). One test per condition, plus a
part model that fails several at once (every issue is listed, not just the first)."""

import copy

import pytest

from app.schemas.part_model import PartFeatures, Stock
from app.services.part_model.gate import gate_issues

HOLE = {
    "id": "F1",
    "type": "HOLE",
    "params": {"diameter": 10},
    "location": {"face": "top"},
    "source_refs": ["dimensions[0]"],
    "confidence": "high",
}
POCKET = {
    "id": "F2",
    "type": "POCKET",
    "params": {"length": 20, "width": 10, "depth": 5},
    "location": {"face": "top"},
    "source_refs": ["dimensions[1]"],
    "confidence": "high",
}
OD = {
    "id": "F1",
    "type": "OD_CYLINDER",
    "params": {"diameter": 30, "length": 90},
    "location": {"face": "unknown", "axial_position": {"from_end": "left", "distance_mm": 0}},
    "source_refs": ["dimensions[0]"],
    "confidence": "high",
}
PRISMATIC = {
    "material": {"material_code": "AL_6061_T6", "source_refs": ["material[0]"]},
    "bounding_box": {"x": 60, "y": 40, "z": 20},
    "features": [HOLE, POCKET],
}
BLOCK = {
    "shape": "block",
    "dimensions": {"x": 66, "y": 46, "z": 26},
    "material_code": "AL_6061_T6",
    "source": "user",
}
ROUND = {
    "material": {"material_code": "EN8_C40"},
    "bounding_box": {"x": 30, "y": 30, "z": 90},
    "features": [OD],
}
BAR = {
    "shape": "round_bar",
    "dimensions": {"diameter": 40, "length": 150},
    "material_code": "EN8_C40",
    "source": "user",
}


def issues(part=PRISMATIC, stock=BLOCK):
    return gate_issues(
        PartFeatures.model_validate(copy.deepcopy(part)),
        Stock.model_validate(stock) if stock else None,
    )


def codes(found):
    return [(i.code, i.feature_id) for i in found]


def with_features(part, *features):
    return {**part, "features": list(features)}


# ── passing ─────────────────────────────────────────────────────────────────
def test_complete_prismatic_part_passes():
    assert issues() == []


def test_complete_turned_part_passes():
    assert issues(ROUND, BAR) == []


# ── one test per condition ──────────────────────────────────────────────────
def test_material_code_must_be_resolved():
    part = {**PRISMATIC, "material": {"material_code": None, "raw_text": "STEEL"}}
    found = issues(part)
    assert codes(found) == [("MATERIAL_MISSING", None)]
    assert found[0].message == (
        "Material not set: choose it from the tooling materials list (drawing says: STEEL)"
    )


def test_bounding_box_must_be_present():
    assert codes(issues({**PRISMATIC, "bounding_box": None})) == [("BOUNDING_BOX_MISSING", None)]


def test_at_least_one_feature():
    assert codes(issues(with_features(PRISMATIC))) == [("NO_FEATURES", None)]


def test_missing_required_params_block_one_issue_each():
    pocket = {**POCKET, "params": {"length": 20}}
    found = issues(with_features(PRISMATIC, HOLE, pocket))
    assert [(i.code, i.feature_id, i.feature_type, i.param) for i in found] == [
        ("PARAM_MISSING", "F2", "POCKET", "width"),
        ("PARAM_MISSING", "F2", "POCKET", "depth"),
    ]
    assert [i.message for i in found] == [
        "F2 (POCKET): width missing",
        "F2 (POCKET): depth missing",
    ]


def test_optional_params_are_not_required():
    hole = {**HOLE, "params": {"diameter": 10}}  # no depth / through: optional for HOLE
    assert issues(with_features(PRISMATIC, hole)) == []


def test_unknown_face_blocks_a_non_rotational_feature():
    hole = {**HOLE, "location": {"face": "unknown"}}
    found = issues(with_features(PRISMATIC, hole))
    assert codes(found) == [("FACE_UNKNOWN", "F1")]
    assert found[0].message == "F1 (HOLE): face unknown - set it, or acknowledge that it is unknown"


def test_acknowledged_unknown_face_passes():
    hole = {**HOLE, "location": {"face": "unknown", "face_acknowledged": True}}
    assert issues(with_features(PRISMATIC, hole)) == []


def test_rotational_feature_needs_no_face_but_an_axial_position():
    od = {**OD, "location": {"face": "unknown"}}
    found = issues(with_features(ROUND, od), BAR)
    assert codes(found) == [("AXIAL_POSITION_MISSING", "F1")]
    assert found[0].message.startswith("F1 (OD_CYLINDER): axial position missing")


def test_acknowledging_the_face_does_not_replace_the_axial_position():
    od = {**OD, "location": {"face": "unknown", "face_acknowledged": True}}
    assert codes(issues(with_features(ROUND, od), BAR)) == [("AXIAL_POSITION_MISSING", "F1")]


CHAMFER = {
    "id": "F2",
    "type": "CHAMFER_EDGE",
    "params": {"size": 1},
    "location": {"face": "unknown"},
    "source_refs": ["notes[0]"],
    "confidence": "medium",
}
AT_RIGHT_END = {"from_end": "right", "distance_mm": 0}


# ── holes, chamfers... ('both' types) on a round part: face OR axial position ─
def test_on_a_round_part_a_both_domain_feature_may_use_an_axial_position():
    chamfer = {**CHAMFER, "location": {"face": "unknown", "axial_position": AT_RIGHT_END}}
    assert issues(with_features(ROUND, OD, chamfer), BAR) == []
    hole = {**HOLE, "id": "F3", "location": {"face": "unknown", "axial_position": AT_RIGHT_END}}
    assert issues(with_features(ROUND, OD, hole), BAR) == []


def test_on_a_round_part_a_face_alone_still_places_it():
    chamfer = {**CHAMFER, "location": {"face": "right"}}
    assert issues(with_features(ROUND, OD, chamfer), BAR) == []


def test_on_a_round_part_a_both_domain_feature_needs_a_face_or_an_axial_position():
    found = issues(with_features(ROUND, OD, CHAMFER), BAR)
    assert codes(found) == [("FACE_UNKNOWN", "F2")]
    assert found[0].message == (
        "F2 (CHAMFER_EDGE): face unknown - set a face or an axial position, or acknowledge "
        "that it is unknown"
    )
    acknowledged = {**CHAMFER, "location": {"face": "unknown", "face_acknowledged": True}}
    assert issues(with_features(ROUND, OD, acknowledged), BAR) == []


def test_on_a_prismatic_part_an_axial_position_does_not_replace_the_face():
    """Unchanged for non-round parts: no turned-only feature, so no turning axis."""
    hole = {**HOLE, "location": {"face": "unknown", "axial_position": AT_RIGHT_END}}
    found = issues(with_features(PRISMATIC, hole, POCKET))
    assert codes(found) == [("FACE_UNKNOWN", "F1")]
    assert "set it, or acknowledge" in found[0].message


# ── round part: turning axis ─────────────────────────────────────────────────
@pytest.mark.parametrize(
    "bbox, why",
    [
        ({"x": 50, "y": 50, "z": 50}, "all three bounding-box sides are equal (50 x 50 x 50 mm)"),
        ({"x": 89.5, "y": 89.49, "z": 216.9}, "no two bounding-box sides are equal"),
    ],
)
def test_round_part_with_an_unclear_turning_axis_is_flagged(bbox, why):
    found = issues(
        {**ROUND, "bounding_box": bbox}, {**BAR, "dimensions": {"diameter": 10, "length": 10}}
    )
    # the stock size cannot be checked either, so it is not reported as too small
    assert codes(found) == [("TURNING_AXIS_UNCLEAR", None)]
    assert why in found[0].message
    assert found[0].message.endswith("Pick the turning axis (x, y or z).")


def test_the_turning_axis_picked_by_the_user_clears_the_flag():
    bbox = {"x": 89.5, "y": 89.49, "z": 216.9, "turning_axis": "z"}
    big = {**BAR, "dimensions": {"diameter": 100, "length": 250}}
    assert issues({**ROUND, "bounding_box": bbox}, big) == []
    too_small = {**BAR, "dimensions": {"diameter": 89.5, "length": 250}}
    assert codes(issues({**ROUND, "bounding_box": bbox}, too_small)) == [("STOCK_TOO_SMALL", None)]


def test_a_prismatic_cube_needs_no_turning_axis():
    cube = {**PRISMATIC, "bounding_box": {"x": 30, "y": 30, "z": 30}}
    assert issues(cube, {**BLOCK, "dimensions": {"x": 40, "y": 40, "z": 40}}) == []


def test_stock_must_be_present():
    assert codes(issues(stock=None)) == [("STOCK_MISSING", None)]


def test_stock_material_must_be_the_part_material():
    found = issues(stock={**BLOCK, "material_code": "MS_E250"})
    assert codes(found) == [("STOCK_MATERIAL_MISMATCH", None)]
    assert found[0].message == "Stock material MS_E250 is not the part material AL_6061_T6"


@pytest.mark.parametrize(
    "dimensions",
    [
        {"x": 60, "y": 46, "z": 26},  # equal on one axis is not larger
        {"x": 66, "y": 46, "z": 19},
    ],
)
def test_stock_must_hold_the_part(dimensions):
    found = issues(stock={**BLOCK, "dimensions": dimensions})
    assert codes(found) == [("STOCK_TOO_SMALL", None)]
    assert "cannot hold the part (60 x 40 x 20 mm)" in found[0].message


def test_stock_may_be_turned_to_hold_the_part():
    assert issues(stock={**BLOCK, "dimensions": {"x": 26, "y": 66, "z": 46}}) == []


def test_round_bar_too_short_for_a_turned_part():
    found = issues(ROUND, {**BAR, "dimensions": {"diameter": 40, "length": 90}})
    assert codes(found) == [("STOCK_TOO_SMALL", None)]
    assert "40 dia x 90 mm round bar" in found[0].message


def test_turned_part_with_its_length_written_first():
    """The lite model wrote the locknut as 216.9 x 89.5 x 89.5 (length first)."""
    part = {**ROUND, "bounding_box": {"x": 90, "y": 30, "z": 30}}
    assert issues(part, BAR) == []


def test_user_added_features_go_through_the_same_gate():
    user_hole = {
        **HOLE,
        "id": "F3",
        "origin": "user",
        "source_refs": [],
        "params": {},
        "location": {"face": "unknown"},
    }
    assert codes(issues(with_features(PRISMATIC, HOLE, POCKET, user_hole))) == [
        ("PARAM_MISSING", "F3"),
        ("FACE_UNKNOWN", "F3"),
    ]


# ── several at once ─────────────────────────────────────────────────────────
def test_every_failed_condition_is_listed():
    part = {
        "material": {"material_code": None},
        # a turned feature makes it a round part; its turning axis is picked (x)
        "bounding_box": {"x": 60, "y": 40, "z": 20, "turning_axis": "x"},
        "features": [
            {**HOLE, "params": {}, "location": {"face": "unknown"}},
            {**POCKET, "params": {"length": 20, "width": 10}},
            {**OD, "id": "F3", "location": {"face": "unknown"}},
        ],
    }
    found = issues(part, {**BLOCK, "dimensions": {"x": 10, "y": 10, "z": 10}})
    assert [(i.code, i.feature_id, i.param) for i in found] == [
        ("MATERIAL_MISSING", None, None),
        ("PARAM_MISSING", "F1", "diameter"),
        ("FACE_UNKNOWN", "F1", None),
        ("PARAM_MISSING", "F2", "depth"),
        ("AXIAL_POSITION_MISSING", "F3", None),
        ("STOCK_SHAPE_MISMATCH", None, None),  # a block for a round part
        ("STOCK_TOO_SMALL", None, None),
    ]


def test_nothing_at_all():
    assert codes(issues(PartFeatures().model_dump(), None)) == [
        ("MATERIAL_MISSING", None),
        ("BOUNDING_BOX_MISSING", None),
        ("NO_FEATURES", None),
        ("STOCK_MISSING", None),
    ]
