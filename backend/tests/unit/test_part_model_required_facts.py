"""
Module 2.5, Phase A3: required verified facts block confirmation until each is used by a
feature or set aside with a reason; tolerances and finishes follow a feature's source_refs.

- facts.required_refs: Module 1's P1 items minus the material, notes and general tolerances;
- generation stores unassigned_required; the gate asks for each (UNASSIGNED_FACT);
- PATCH: set_aside is edited like a list, an entry goes when its fact is assigned; each
  feature's tolerances / surface finishes are built again from its source_refs.
"""

import copy

import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.schemas.part_model import PartFeatures
from app.schemas.verification import PatchOperation
from app.services.part_model import facts
from app.services.part_model.gate import gate_issues
from app.services.part_model.patching import apply_part_patch
from tests.unit.test_part_model_structuring import ALIASES, GOOD, HOLE, VERIFIED, check


def _generated(output=GOOD, verified=VERIFIED) -> dict:
    return check(output, verified=verified).part.model_dump(mode="json")


def _patch(part: dict, ops: list[dict], verified=VERIFIED) -> PartFeatures:
    new, _ = apply_part_patch(
        copy.deepcopy(part),
        None,
        [PatchOperation(**o) for o in ops],
        verified=verified,
        material_codes=set(ALIASES.values()),
    )
    return new


def _unassigned(code: str, part: PartFeatures) -> list[str]:
    return [i.source_ref for i in gate_issues(part, None) if i.code == code]


# ── which facts are required ────────────────────────────────────────────────
def test_required_facts_are_module_1_p1_items_without_material_notes_general_tolerances():
    verified = copy.deepcopy(VERIFIED)
    verified["tolerances"].append(
        {"id": "t2", "tol_type": "general", "standard": "ISO 2768-m", "raw_text": "ISO 2768-m"}
    )
    verified["dimensions"].append(
        {"id": "d7", "dim_type": "length", "value": 5, "unit": "mm", "raw_text": "5",
         "source": "title_block"}
    )  # fmt: skip
    assert facts.required_refs(verified) == {
        "features[0]", "features[1]",
        # d1 diameter, d2 depth, d3-d5 lengths; not d6 (location: P2) or d7 (title block)
        "dimensions[0]", "dimensions[1]", "dimensions[2]", "dimensions[3]", "dimensions[4]",
        "tolerances[0]",  # the H7 fit; not t2, the general tolerance
        "threads[0]",
    }  # fmt: skip  - not material, notes, surface finish (P2), metadata


def test_items_without_an_id_are_not_required_and_do_not_fail():
    verified = copy.deepcopy(VERIFIED)
    del verified["features"][0]["id"]
    assert "features[0]" not in facts.required_refs(verified)


# ── generation and the gate ─────────────────────────────────────────────────
def test_generation_stores_the_unassigned_required_facts():
    output = copy.deepcopy(GOOD)
    output["features"] = [f for f in output["features"] if f["type"] != "THREADED_HOLE"]
    result = check(output)
    part = result.part
    assert {"features[1]", "threads[0]"} <= set(part.unassigned_required)
    assert set(part.unassigned_required) <= set(part.unassigned_facts)
    assert set(part.unassigned_required) <= facts.required_refs(VERIFIED)
    assert "notes[1]" in part.unassigned_facts and "notes[1]" not in part.unassigned_required
    assert sorted(_unassigned("UNASSIGNED_FACT", part)) == sorted(part.unassigned_required)
    issue = next(i for i in gate_issues(part, None) if i.code == "UNASSIGNED_FACT")
    assert "assign it to a feature, or set it aside with a reason" in issue.message


def test_a_rejected_features_required_facts_block_confirmation():
    result = check({**GOOD, "features": [GOOD["features"][0], {"type": "NOT_A_TYPE",
                    "source_refs": ["features[1]", "threads[0]"]}, GOOD["features"][2]]})  # fmt: skip
    assert len(result.rejected_features) == 1
    assert {"features[1]", "threads[0]"} <= set(_unassigned("UNASSIGNED_FACT", result.part))


def test_a_draft_stored_before_phase_a_has_no_required_list_until_edited():
    stored = _generated()
    stored.pop("unassigned_required")
    stored.pop("set_aside")
    stored["features"] = [f for f in stored["features"] if f["type"] != "THREADED_HOLE"]
    stored["unassigned_facts"] += ["features[1]", "threads[0]"]
    old = PartFeatures.model_validate(stored)
    assert old.unassigned_required == [] and old.set_aside == []
    edited = _patch(stored, [{"op": "replace", "path": "/material/material_code",
                              "value": "AL_6061_T6"}])  # fmt: skip
    assert {"features[1]", "threads[0]"} <= set(edited.unassigned_required)


# ── set aside ───────────────────────────────────────────────────────────────
def _without_tapped() -> dict:
    output = copy.deepcopy(GOOD)
    output["features"] = [f for f in output["features"] if f["type"] != "THREADED_HOLE"]
    return _generated(output)


def test_setting_a_fact_aside_with_a_reason_clears_its_gate_issue():
    part = _without_tapped()
    reason = "shown for reference only"
    new = _patch(part, [
        {"op": "add", "path": "/set_aside/-", "value": {"ref": "threads[0]", "reason": reason}},
        {"op": "add", "path": "/set_aside/-", "value": {"ref": "features[1]", "reason": reason}},
    ])  # fmt: skip
    assert [(a.ref, a.reason) for a in new.set_aside] == [
        ("threads[0]", reason), ("features[1]", reason)
    ]  # fmt: skip
    assert "threads[0]" in new.unassigned_facts  # still unassigned, but not required
    assert {"threads[0]", "features[1]"}.isdisjoint(new.unassigned_required)
    assert {"threads[0]", "features[1]"}.isdisjoint(_unassigned("UNASSIGNED_FACT", new))
    undone = _patch(new.model_dump(mode="json"), [{"op": "remove", "path": "/set_aside/0"}])
    assert "threads[0]" in undone.unassigned_required


@pytest.mark.parametrize("reason", ["", "   "])
def test_a_reason_is_required(reason):
    with pytest.raises(AppError) as err:
        _patch(_without_tapped(), [{"op": "add", "path": "/set_aside/-",
                                    "value": {"ref": "threads[0]", "reason": reason}}])  # fmt: skip
    assert err.value.code == "SCHEMA_VALIDATION_FAILED"
    assert err.value.details["errors"][0]["path"].startswith("/set_aside/0/reason")


def test_only_an_unassigned_fact_can_be_set_aside():
    with pytest.raises(AppError) as err:
        _patch(_generated(), [{"op": "add", "path": "/set_aside/-",
                               "value": {"ref": "threads[0]", "reason": "x"}}])  # fmt: skip
    assert err.value.code == "SET_ASIDE_NOT_UNASSIGNED"
    assert err.value.details == {"source_refs": ["threads[0]"]}


def test_a_set_aside_fact_must_exist():
    with pytest.raises(AppError) as err:
        _patch(_without_tapped(), [{"op": "add", "path": "/set_aside/-",
                                    "value": {"ref": "threads[9]", "reason": "x"}}])  # fmt: skip
    assert err.value.code == "UNKNOWN_SOURCE_REF"


def test_a_fact_set_aside_twice_is_refused():
    entry = {"ref": "threads[0]", "reason": "x"}
    with pytest.raises(AppError) as err:
        _patch(_without_tapped(), [{"op": "add", "path": "/set_aside/-", "value": entry},
                                   {"op": "add", "path": "/set_aside/-", "value": entry}])  # fmt: skip
    assert err.value.code == "INVALID_PATCH"


def test_an_entry_goes_when_its_fact_is_assigned():
    part = _patch(_without_tapped(), [{"op": "add", "path": "/set_aside/-",
                                       "value": {"ref": "threads[0]", "reason": "x"}}])  # fmt: skip
    hole = next(i for i, f in enumerate(part.features) if f.type == "HOLE")
    assigned = _patch(part.model_dump(mode="json"), [
        {"op": "add", "path": f"/features/{hole}/source_refs/-", "value": "threads[0]"}
    ])  # fmt: skip
    assert assigned.set_aside == []
    assert "threads[0]" not in assigned.unassigned_facts


def test_the_lists_must_agree_in_the_stored_model():
    part = _without_tapped()
    part["set_aside"] = [{"ref": "threads[0]", "reason": "x"}]  # still also required
    with pytest.raises(ValidationError, match="required / set-aside facts must be unassigned"):
        PartFeatures.model_validate(part)


# ── tolerances and finishes follow source_refs ──────────────────────────────
def test_a_feature_added_by_hand_with_refs_gets_their_tolerance_and_finish():
    part = _generated()
    hole = next(i for i, f in enumerate(part["features"]) if f["type"] == "HOLE")
    removed = _patch(part, [{"op": "remove", "path": f"/features/{hole}"}])
    assert "tolerances[0]" in removed.unassigned_required
    added = _patch(removed.model_dump(mode="json"), [{"op": "add", "path": "/features/-", "value": {
        "type": "HOLE", "params": {"diameter": 10}, "location": {"face": "top"},
        "source_refs": ["features[0]", "dimensions[0]", "tolerances[0]", "surface_finish[0]"],
        "confidence": "high",
    }}])  # fmt: skip
    new = added.features[-1]
    assert new.origin == "user"
    assert [(t.source_ref, t.fit_code) for t in new.tolerances] == [("tolerances[0]", "H7")]
    assert [(s.source_ref, s.value) for s in new.surface_finishes] == [("surface_finish[0]", 1.6)]
    assert "tolerances[0]" not in added.unassigned_required


def test_removing_a_tolerance_ref_removes_its_tolerance():
    part = _generated()
    hole = next(i for i, f in enumerate(part["features"]) if f["type"] == "HOLE")
    refs = [r for r in HOLE["source_refs"] if r != "tolerances[0]"]
    edited = _patch(part, [{"op": "replace", "path": f"/features/{hole}/source_refs",
                            "value": [*refs, "dimensions[4]"]}])  # fmt: skip
    f = edited.features[hole]
    assert f.tolerances == [] and f.user_edited
    assert "tolerances[0]" in edited.unassigned_required


def test_a_tolerance_written_by_the_client_is_replaced_by_the_facts():
    part = _generated()
    hole = next(i for i, f in enumerate(part["features"]) if f["type"] == "HOLE")
    edited = _patch(part, [{"op": "replace", "path": f"/features/{hole}/tolerances", "value": []}])
    assert [t.source_ref for t in edited.features[hole].tolerances] == ["tolerances[0]"]


def test_gdt_frames_are_required_and_datum_markers_are_not():
    """Datum markers wait for Phase D (a place to store datums); frames are required."""
    verified = copy.deepcopy(VERIFIED)
    verified["gdt"] = [
        {"id": "g1", "kind": "frame", "symbol": "position", "value": 0.1, "datums": ["A"],
         "raw_text": "⌖ Ø0.1 A"},
        {"id": "g2", "kind": "datum", "datum_label": "A", "raw_text": "A"},
    ]  # fmt: skip
    required = facts.required_refs(verified)
    assert "gdt[0]" in required and "gdt[1]" not in required


def test_a_general_table_row_typed_plus_minus_is_not_required():
    verified = copy.deepcopy(VERIFIED)
    verified["tolerances"] += [
        {"id": "t2", "tol_type": "plus_minus", "upper": 0.03, "lower": -0.03,
         "raw_text": ".XX = ±.03", "source": "notes_area"},
        {"id": "t3", "tol_type": "plus_minus", "upper": 0.1, "lower": -0.1,
         "raw_text": "±0.1", "source": "drawing_area"},  # a real tolerance, linked to nothing
    ]  # fmt: skip
    required = facts.required_refs(verified)
    assert "tolerances[1]" not in required and "tolerances[2]" in required
