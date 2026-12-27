"""
Module 2.5: the three findings of the final check on c2p_db.
a. a param that is not one of the feature type's params (locknut: flatness on an ID_BORE);
b. a tolerance typed "limits" whose values are deviations (bush: "0 / -0.030" on Ø60);
c. a stock shape that does not fit the part (a block accepted for the turned bush).
"""

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.schemas.part_model import (
    CHECK_PARAMS_OF_TYPE,
    OPTIONAL_PARAMS,
    PARAM_NAMES,
    REQUIRED_PARAMS,
    Feature,
    PartFeatures,
    PartModelOut,
    Stock,
)
from app.schemas.verification import PatchOperation
from app.services.part_model.gate import gate_issues
from app.services.part_model.material import MaterialLookup
from app.services.part_model.patching import apply_part_patch
from app.services.part_model.structuring import check_output

FIXTURES = Path(__file__).parent / "fixtures"
MOUNTING = json.loads((FIXTURES / "mounting_block_verified.json").read_text(encoding="utf-8"))
LOOKUP = MaterialLookup(
    aliases={"STEEL": "GENERIC_STEEL"},
    materials=[{"material_code": "GENERIC_STEEL", "category": "carbon_steel",
                "common_name": "Steel (unspecified grade)"}],
)  # fmt: skip

# the locknut's stored F2, as generated before this fix
BORE = {
    "id": "F2", "type": "ID_BORE", "params": {"diameter": 76.2, "ra": 1.6, "flatness": 0.0508},
    "location": {"face": "unknown", "axial_position": {"from_end": "left", "distance_mm": 0}},
    "source_refs": ["dimensions[3]"], "confidence": "high",
}  # fmt: skip
TURNED = {
    "material": {"material_code": "GENERIC_STEEL", "source_refs": ["material[0]"]},
    "bounding_box": {"x": 64, "y": 64, "z": 76, "source_refs": ["dimensions[0]"]},
    "features": [],
}
BAR = {"shape": "round_bar", "dimensions": {"diameter": 70, "length": 82},
       "material_code": "GENERIC_STEEL", "source": "user"}  # fmt: skip


def gate(part, stock=BAR):
    return gate_issues(
        PartFeatures.model_validate(copy.deepcopy(part)),
        Stock.model_validate(stock) if stock else None,
    )


def codes(found):
    return [(i.code, i.feature_id) for i in found]


# ── a. params of the type only ─────────────────────────────────────────────
def test_new_data_with_a_param_the_type_does_not_have_is_refused():
    with pytest.raises(ValidationError) as err:
        Feature.model_validate(BORE, context=CHECK_PARAMS_OF_TYPE)
    assert "F2: flatness not a param of ID_BORE (its params: diameter, depth, it_grade, ra, " \
        "through)" in str(err.value)  # fmt: skip


def test_a_stored_row_stays_readable_and_the_gate_blocks_it():
    """The locknut draft in c2p_db was stored before the rule: reading it must not fail (GET,
    the response model, Module 4), and confirming is blocked until the param is removed."""
    f = Feature.model_validate(BORE)
    assert f.params.flatness == 0.0508 and f.params_not_allowed() == ["flatness"]
    found = gate({**TURNED, "features": [BORE]})
    issue = next(i for i in found if i.code == "PARAM_NOT_ALLOWED")
    assert (issue.feature_id, issue.param) == ("F2", "flatness")
    assert issue.message == "F2 (ID_BORE): flatness not a param of ID_BORE - remove it"


def test_the_response_model_accepts_a_stored_row():
    """FastAPI validates the dumped response again: that must not apply the rule."""
    out = {
        "part_model_id": "00000000-0000-0000-0000-000000000001",
        "drawing_id": "00000000-0000-0000-0000-000000000002",
        "verification_id": "00000000-0000-0000-0000-000000000003",
        "verification_version": 1, "version": 1, "status": "draft", "revision": 1,
        "features_json": {**TURNED, "features": [BORE]}, "missing_fields": [],
        "can_confirm": False, "rejected_features": [], "generation_notes": [],
        "generated_by": "x", "created_at": "2026-12-22T10:00:00+05:30",
        "updated_at": "2026-12-22T10:00:00+05:30",
    }  # fmt: skip
    assert PartModelOut.model_validate(out).features_json.features[0].params.flatness == 0.0508


def test_every_type_accepts_its_own_params():
    for t in REQUIRED_PARAMS:
        allowed = REQUIRED_PARAMS[t] + OPTIONAL_PARAMS[t]
        assert set(allowed) <= set(PARAM_NAMES)
        params = {p: (True if p in ("through", "open") else "M6" if "thread" in p else
                      7 if p == "it_grade" else 1.0) for p in allowed}  # fmt: skip
        data = {"id": "F1", "type": t, "params": params, "location": {"face": "top"},
                "source_refs": ["dimensions[0]"], "confidence": "high"}  # fmt: skip
        assert Feature.model_validate(data, context=CHECK_PARAMS_OF_TYPE).params_not_allowed() == []


def _patch(part, ops, stock=None):
    return apply_part_patch(
        copy.deepcopy(part), stock, [PatchOperation(**o) for o in ops],
        verified={"dimensions": [{"value": 76.2}, {"value": 1}, {"value": 2}, {"value": 3}],
                  "material": [{"raw_text": "STEEL"}]},
        material_codes={"GENERIC_STEEL"},
    )  # fmt: skip


def problems(err) -> str:
    return " | ".join(e["problem"] for e in err.value.details["errors"])


def test_patch_cannot_add_a_param_the_type_does_not_have():
    clean = {**TURNED, "features": [{**BORE, "params": {"diameter": 76.2}}]}
    with pytest.raises(AppError) as err:
        _patch(clean, [{"op": "add", "path": "/features/0/params/flatness", "value": 0.05}])
    assert (err.value.status_code, err.value.code) == (422, "SCHEMA_VALIDATION_FAILED")
    assert "flatness not a param of ID_BORE" in problems(err)


def test_patch_changing_the_type_must_drop_params_of_the_old_type():
    hole = {"id": "F1", "type": "HOLE", "params": {"diameter": 10, "through": True},
            "location": {"face": "top"}, "source_refs": ["dimensions[1]"], "confidence": "high"}  # fmt: skip
    part = {**TURNED, "features": [hole]}
    with pytest.raises(AppError):  # SLOT has no diameter / through
        _patch(part, [{"op": "replace", "path": "/features/0/type", "value": "SLOT"}])
    edited, _ = _patch(part, [
        {"op": "replace", "path": "/features/0/type", "value": "SLOT"},
        {"op": "remove", "path": "/features/0/params/diameter"},
        {"op": "remove", "path": "/features/0/params/through"},
    ])  # fmt: skip
    assert edited.features[0].type == "SLOT"


def test_patch_on_a_stored_row_names_the_param_to_remove_and_removing_it_works():
    stored = {**TURNED, "features": [BORE]}
    with pytest.raises(AppError) as err:
        _patch(stored, [{"op": "add", "path": "/features/0/params/ra", "value": 0.8}])
    assert "flatness not a param of ID_BORE" in problems(err)
    edited, _ = _patch(stored, [{"op": "remove", "path": "/features/0/params/flatness"}])
    assert edited.features[0].params_not_allowed() == []


def test_generation_drops_gemini_params_the_type_does_not_have_with_a_note():
    """The mounting block's slot: lite gives through=true, which SLOT does not have. The slot
    is kept (Gemini's unknown keys are dropped the same way), with a note."""
    slot = {"type": "SLOT", "params": {"width": 12, "through": True, "open": True},
            "face": "bottom", "face_view": "FRONT VIEW", "face_view_edge": "bottom",
            "source_refs": ["features[4]", "dimensions[19]"], "confidence": "high"}  # fmt: skip
    result = check_output({"features": [slot]}, MOUNTING, LOOKUP)
    f = result.part.features[0]
    assert (f.type, f.params.width, f.params.through, f.params.open) == ("SLOT", 12, None, True)
    assert any(
        n.startswith("F1 (SLOT): through=True dropped - not a param of SLOT (its params: width, "
                     "depth, length, it_grade, open)") for n in result.notes
    )  # fmt: skip


def test_generation_keeps_params_of_the_type_without_a_note():
    hole = {"type": "HOLE", "params": {"diameter": 6.6, "through": True}, "face": "top",
            "face_view": "TOP VIEW", "source_refs": ["features[0]", "dimensions[12]"],
            "confidence": "high"}  # fmt: skip
    result = check_output({"features": [hole]}, MOUNTING, LOOKUP)
    assert result.part.features[0].params.through is True
    assert not [n for n in result.notes if "dropped" in n]


# ── b. limits that look like deviations ────────────────────────────────────
# the bush's verified data (c2p_db, verification version 2), the facts that matter here
BUSH = {
    "metadata": [{"key": "units", "raw_text": "mm"}],
    "material": [{"id": "m1", "item_kind": "base_material", "family": "steel", "raw_text": "STEEL"}],
    "features": [{"id": "f2", "feature_type": "od_cylinder", "count": 1, "raw_text": "Ø60 h7"}],
    "dimensions": [
        {"id": "d2", "unit": "mm", "value": 60.0, "dim_type": "diameter", "raw_text": "Ø60 h7",
         "feature_ref": "f2"},
        {"id": "d5", "unit": "mm", "value": 62.0, "dim_type": "length", "raw_text": "62"},
    ],
    "tolerances": [
        {"id": "t1", "fit_code": "h7", "raw_text": "h7", "tol_type": "fit", "dimension_ref": "d2"},
        {"id": "t2", "lower": -0.03, "upper": 0.0, "raw_text": "0 / -0.030", "tol_type": "limits",
         "dimension_ref": "d2"},
    ],
}  # fmt: skip
OD60 = {"type": "OD_CYLINDER", "params": {"diameter": 60, "length": 62, "it_grade": 7},
        "face": "unknown", "axial_position": {"from_end": "left", "distance_mm": 0},
        "source_refs": ["features[0]", "dimensions[0]", "dimensions[1]"], "confidence": "high"}  # fmt: skip


def test_the_bush_tolerance_is_flagged_not_converted():
    part = check_output({"features": [OD60]}, BUSH, LOOKUP).part
    tol = part.features[0].tolerances
    assert [(t.tol_type, t.upper_mm, t.lower_mm, t.nominal_mm) for t in tol] == [
        ("fit", None, None, 60.0), ("limits", 0.0, -0.03, 60.0)]  # kept as verified  # fmt: skip
    found = [i for i in gate(part.model_dump(), BAR) if i.code == "TOLERANCE_TYPE_SUSPECT"]
    assert len(found) == 1 and found[0].feature_id == "F1"
    assert found[0].message == (
        "F1 (OD_CYLINDER): tolerance '0 / -0.030' (tolerances[1]) is typed 'limits' (upper / "
        "lower size) but 0 / -0.03 mm look like deviations - a size cannot be zero or negative. "
        "Fix the tolerance type in verification (limits -> plus/minus) and generate the part "
        "model again."
    )


def _tol(**t):
    return {"source_ref": "tolerances[0]", "tol_type": "limits", "text": "x", "text_unit": "mm"} | t


def _flagged(tolerance, params=None):
    od = {"id": "F1", "type": "OD_CYLINDER", "params": params or {"diameter": 60, "length": 62},
          "location": {"face": "unknown", "axial_position": {"from_end": "left", "distance_mm": 0}},
          "source_refs": ["dimensions[0]"], "confidence": "high", "tolerances": [tolerance]}  # fmt: skip
    return [i for i in gate({**TURNED, "features": [od]}) if i.code == "TOLERANCE_TYPE_SUSPECT"]


@pytest.mark.parametrize(
    "tolerance, flagged",
    [
        (_tol(upper_mm=60.0, lower_mm=59.97, nominal_mm=60), False),  # real limits
        (_tol(upper_mm=0.0, lower_mm=-0.03, nominal_mm=60), True),  # zero / negative
        (_tol(upper_mm=0.05, lower_mm=0.02, nominal_mm=60), True),  # far below Ø60
        (_tol(upper_mm=5.9, lower_mm=5.8, nominal_mm=60), True),  # under 10 %
        (_tol(upper_mm=6.1, lower_mm=6.0, nominal_mm=60), False),  # 10 % and over: a size
        (_tol(upper_mm=0.05, lower_mm=0.02), True),  # no link: the feature's smallest size (60)
        # linked to a 2 mm dimension of a Ø60 feature: 2.0-2.1 are sizes of that dimension
        (_tol(upper_mm=2.1, lower_mm=2.0, nominal_mm=2), False),
        (_tol(tol_type="plus_minus", upper_mm=0.0, lower_mm=-0.03, nominal_mm=60), False),
        (_tol(tol_type="limits", upper_mm=None, lower_mm=None, fit_code="h7"), False),
    ],
)  # fmt: skip
def test_limits_that_look_like_deviations(tolerance, flagged):
    assert bool(_flagged(tolerance)) is flagged


def test_without_a_link_the_smallest_size_of_the_feature_is_the_nominal():
    """A 2.0-2.1 limits on a feature that is 2 long (and 60 across) is a size, not a
    deviation: unlinked, the nominal is the smallest size of the feature, not its diameter."""
    assert _flagged(_tol(upper_mm=2.1, lower_mm=2.0), {"diameter": 60, "length": 2}) == []
    assert _flagged(_tol(upper_mm=0.15, lower_mm=0.1), {"diameter": 60, "length": 2}) != []


# ── c. stock shape ─────────────────────────────────────────────────────────
OD = {"id": "F1", "type": "OD_CYLINDER", "params": {"diameter": 60, "length": 62},
      "location": {"face": "unknown", "axial_position": {"from_end": "left", "distance_mm": 0}},
      "source_refs": ["dimensions[0]"], "confidence": "high"}  # fmt: skip
POCKET = {"id": "F1", "type": "POCKET", "params": {"length": 20, "width": 10, "depth": 5},
          "location": {"face": "top"}, "source_refs": ["dimensions[0]"], "confidence": "high"}  # fmt: skip
ROUND = {**TURNED, "features": [OD]}
PRISMATIC = {**TURNED, "bounding_box": {"x": 64, "y": 50, "z": 30}, "features": [POCKET]}
BLOCK = {"shape": "block", "dimensions": {"x": 70, "y": 70, "z": 82},
         "material_code": "GENERIC_STEEL", "source": "user"}  # fmt: skip
PLATE = BLOCK | {"shape": "plate", "dimensions": {"x": 70, "y": 56, "z": 36}}


@pytest.mark.parametrize(
    "part, stock, mismatch",
    [(ROUND, BLOCK, True), (ROUND, PLATE | {"dimensions": {"x": 70, "y": 70, "z": 82}}, True),
     (ROUND, BAR, False), (PRISMATIC, BAR, True), (PRISMATIC, PLATE, False),
     (PRISMATIC, BLOCK, False)],
)  # fmt: skip
def test_stock_shape_must_fit_the_part(part, stock, mismatch):
    found = [i for i in gate(part, stock) if i.code == "STOCK_SHAPE_MISMATCH"]
    assert bool(found) is mismatch
    if mismatch and part is ROUND:
        assert found[0].message == (
            f"Stock is a {stock['shape']} but the part is round (turned): use round bar stock, "
            "or acknowledge the shape"
        )


def test_the_block_accepted_for_the_bush_is_now_an_issue_the_user_can_acknowledge():
    assert "STOCK_SHAPE_MISMATCH" in [c for c, _ in codes(gate(ROUND, BLOCK))]
    assert "STOCK_SHAPE_MISMATCH" not in [
        c for c, _ in codes(gate(ROUND, BLOCK | {"shape_acknowledged": True}))
    ]
    assert "STOCK_SHAPE_MISMATCH" not in [
        c for c, _ in codes(gate(PRISMATIC, BAR | {"shape_acknowledged": True}))
    ]


def test_acknowledging_the_shape_by_patch():
    part, stock = _patch(ROUND, [{"op": "add", "path": "/stock/shape_acknowledged", "value": True}],
                         stock=BLOCK)  # fmt: skip
    assert stock.shape_acknowledged is True
    assert "STOCK_SHAPE_MISMATCH" not in [i.code for i in gate_issues(part, stock)]
