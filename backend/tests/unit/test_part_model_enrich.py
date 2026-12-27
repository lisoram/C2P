"""
Module 2.5 fixes from the milled test drawing (C2P_TEST_001 mounting block):
1 depths cited but not filled, 2 faces not backed by a view, 3 quantity and position refs,
4 material from family + grade, and fit codes without a unit.

The fixtures are the real verified facts of that drawing and Gemini's real answer
(gemini-3.5-flash-lite, prompt v2, temperature 0) that produced the faulty part model.
"""

import copy
import json
from pathlib import Path

import pytest

from app.core.errors import AppError
from app.schemas.part_model import Feature
from app.schemas.verification import PatchOperation
from app.services.part_model import enrich, facts
from app.services.part_model.material import MaterialLookup, resolve_material, strip_temper
from app.services.part_model.patching import apply_part_patch
from app.services.part_model.structuring import check_output

FIXTURES = Path(__file__).parent / "fixtures"
VERIFIED = json.loads((FIXTURES / "mounting_block_verified.json").read_text(encoding="utf-8"))
LITE_ANSWER = json.loads(
    (FIXTURES / "mounting_block_lite_v2_answer.json").read_text(encoding="utf-8")
)

# a slice of the tooling materials table (the real rows for these codes)
MATERIALS = [
    {"material_code": "AL_6061_T6", "category": "aluminium_wrought",
     "common_name": "Aluminium 6061-T6", "aisi_sae": "6061", "en_name": "AlMg1SiCu",
     "en_number": "EN AW-6061", "uns": "A96061"},
    {"material_code": "AL_6082_T6", "category": "aluminium_wrought",
     "common_name": "Aluminium 6082-T6", "aisi_sae": "6082", "en_name": "AlSi1MgMn",
     "en_number": "EN AW-6082", "uns": "A96082"},
    {"material_code": "AL_1050", "category": "aluminium_wrought",
     "common_name": "Aluminium 1050A (commercially pure)", "aisi_sae": "1050",
     "en_name": "Al99.5", "en_number": "EN AW-1050A", "uns": "A91050"},
    {"material_code": "C45_QT", "category": "carbon_steel", "common_name": "C45 / EN8 class",
     "aisi_sae": "1045", "en_name": "C45", "en_number": "1.0503", "uns": None},
    {"material_code": "GENERIC_STEEL", "category": "carbon_steel",
     "common_name": "Steel (unspecified grade)", "aisi_sae": None, "en_name": None,
     "en_number": None, "uns": None},
]  # fmt: skip
ALIASES = {"6061": "AL_6061_T6", "AL6061": "AL_6061_T6", "1050": "AL_1050",
           "STEEL": "GENERIC_STEEL", "C45": "C45_QT", "6082": "AL_6082_T6"}  # fmt: skip
LOOKUP = MaterialLookup(aliases=ALIASES, materials=MATERIALS)


def check(answer, verified=VERIFIED):
    return check_output(copy.deepcopy(answer), verified, LOOKUP)


def by_type(result, t):
    return [f for f in result.part.features if f.type == t]


def feature(**kw) -> dict:
    base = {"face": "top", "face_view": "TOP VIEW", "confidence": "high", "params": {}}
    return base | kw


# ── 1 depth ─────────────────────────────────────────────────────────────────
def test_lite_answer_cited_the_depths_without_filling_them():
    """The cause: Gemini's own answer has no depth, though it cites the depth facts."""
    pocket, tapped = LITE_ANSWER["features"][1], LITE_ANSWER["features"][2]
    assert "dimensions[15]" in pocket["source_refs"] and "depth" not in pocket["params"]
    assert "threads[0]" in tapped["source_refs"] and "depth" not in tapped["params"]


def test_cited_depths_are_filled_with_a_note():
    result = check(LITE_ANSWER)
    pocket = by_type(result, "POCKET")[0]
    tapped = by_type(result, "THREADED_HOLE")[0]
    assert pocket.params.depth == 8
    assert tapped.params.depth == 12  # the thread depth, not the 15 mm drill depth
    assert any(
        n.startswith(f"{pocket.id} (POCKET): depth 8 filled from dimensions[15]")
        for n in result.notes
    )
    assert any(n.startswith(f"{tapped.id} (THREADED_HOLE): depth 12 filled from threads[0]")
               for n in result.notes)  # fmt: skip


def test_a_depth_gemini_gave_is_kept():
    hole = feature(type="HOLE", params={"diameter": 10, "depth": 20},
                   source_refs=["features[3]", "dimensions[26]", "dimensions[27]"])  # fmt: skip
    result = check({"features": [hole]})
    assert result.part.features[0].params.depth == 20
    assert not [n for n in result.notes if "filled" in n]


def test_several_different_depths_are_not_guessed():
    """A hole citing the 12 and the 15 mm depth (not a threaded type) -> asked, not filled."""
    hole = feature(type="HOLE", params={"diameter": 5},
                   source_refs=["features[2]", "dimensions[24]", "dimensions[23]", "dimensions[25]"])  # fmt: skip
    result = check({"features": [hole]})
    assert result.part.features[0].params.depth is None
    assert any("several depths cited (12, 15)" in n for n in result.notes)


def test_no_depth_for_a_type_without_a_depth_param():
    chamfer = feature(type="CHAMFER_EDGE", params={"size": 1}, face="unknown",
                      source_refs=["dimensions[30]", "dimensions[15]"])  # fmt: skip
    result = check({"features": [chamfer]})
    assert result.part.features[0].params.depth is None


def test_a_filled_depth_is_traceable():
    result = check(LITE_ANSWER)
    for f in result.part.features:
        if f.params.depth is not None:
            assert facts.number_key(f.params.depth) in facts.numbers_of(
                facts.in_mm(VERIFIED), f.source_refs
            )


# ── 2 face ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "view, face",
    [("FRONT VIEW", "front"), ("top view", "top"), ("RIGHT VIEW", "right"),
     ("LEFT SIDE VIEW", "left"), ("REAR VIEW", "back"), ("BACK VIEW", "back"), ("PLAN", "top"),
     ("SECTION A-A", None), (None, None), ("FRONT / TOP", None)],
)  # fmt: skip
def test_view_names_map_to_faces(view, face):
    assert enrich.view_face(view) == face


def test_lite_answer_had_high_confidence_faces_without_a_view():
    """The cause: prompt v2 asked for no view, so 'top' at high confidence was unchecked."""
    assert {f["face"] for f in LITE_ANSWER["features"][2:4]} == {"top"}
    assert all("face_view" not in f for f in LITE_ANSWER["features"])
    result = check(LITE_ANSWER)
    sided = [f for f in result.part.features if f.location.face != "unknown"]
    assert sided and all(f.confidence != "high" for f in sided)


def test_a_face_backed_by_its_view_keeps_high_confidence():
    hole = feature(type="HOLE", params={"diameter": 10}, face="front", face_view="FRONT VIEW",
                   source_refs=["features[3]", "dimensions[26]"])  # fmt: skip
    f = check({"features": [hole]}).part.features[0]
    assert (f.location.face, f.location.view, f.confidence) == ("front", "FRONT VIEW", "high")


def test_a_face_that_contradicts_its_view_is_low():
    """The M6 holes: drawn as circles in the FRONT VIEW, called 'top'."""
    tapped = feature(type="THREADED_HOLE", params={"thread_designation": "M6x1.0-6H"},
                     face="top", face_view="FRONT VIEW",
                     source_refs=["features[2]", "threads[0]"])  # fmt: skip
    result = check({"features": [tapped]})
    f = result.part.features[0]
    assert (f.location.face, f.confidence) == ("top", "low")  # not changed, flagged
    assert any("face 'top' does not match the view it was read from (FRONT VIEW -> front)" in n
               for n in result.notes)  # fmt: skip


@pytest.mark.parametrize("confidence, expected", [("high", "medium"), ("medium", "medium"),
                                                  ("low", "low")])  # fmt: skip
def test_no_view_caps_confidence_at_medium(confidence, expected):
    hole = feature(type="HOLE", params={"diameter": 6.6}, face_view=None,
                   confidence=confidence, source_refs=["features[0]", "dimensions[12]"])  # fmt: skip
    assert check({"features": [hole]}).part.features[0].confidence == expected


def test_unknown_face_and_turned_features_are_not_face_checked():
    chamfer = feature(type="CHAMFER_EDGE", params={"size": 1}, face="unknown", face_view=None,
                      source_refs=["dimensions[30]"])  # fmt: skip
    assert check({"features": [chamfer]}).part.features[0].confidence == "high"


# ── 3 quantity and position refs ────────────────────────────────────────────
def test_quantity_comes_from_the_verified_count():
    result = check(LITE_ANSWER)
    q = {f.type: f.quantity for f in result.part.features}
    assert q["THREADED_HOLE"] == 2 and q["POCKET"] == 1 and q["SLOT"] == 1
    holes = by_type(result, "HOLE")
    assert sorted(h.quantity for h in holes) == [1, 4]  # Ø10 H7 x1, 4X Ø6.6
    assert by_type(result, "CHAMFER_EDGE")[0].quantity == 1  # cites no Module 1 feature


def test_different_counts_leave_quantity_1_with_a_note():
    merged = feature(type="HOLE", params={"diameter": 6.6},
                     source_refs=["features[0]", "features[2]", "dimensions[12]"])  # fmt: skip
    result = check({"features": [merged]})
    assert result.part.features[0].quantity == 1
    assert any("different counts (2 in features[2]" in n and "4 in features[0]" in n
               for n in result.notes)  # fmt: skip


def test_quantity_is_validated_and_editable():
    with pytest.raises(ValueError):
        Feature.model_validate({"id": "F1", "type": "HOLE", "location": {"face": "top"},
                                "confidence": "high", "origin": "user", "quantity": 0})  # fmt: skip
    part = check(LITE_ANSWER).part
    i = next(n for n, f in enumerate(part.features) if f.type == "THREADED_HOLE")
    edited, _ = apply_part_patch(
        part.model_dump(mode="json"), None,
        [PatchOperation(op="replace", path=f"/features/{i}/quantity", value=3)],
        verified=VERIFIED, material_codes={"AL_6061_T6"},
    )  # fmt: skip
    assert edited.features[i].quantity == 3 and edited.features[i].user_edited


def test_a_patched_position_ref_must_exist():
    part = check(LITE_ANSWER).part
    with pytest.raises(AppError) as err:
        apply_part_patch(
            part.model_dump(mode="json"), None,
            [PatchOperation(op="add", path="/features/0/location/position_refs/-", value="dimensions[99]")],
            verified=VERIFIED, material_codes={"AL_6061_T6"},
        )  # fmt: skip
    assert err.value.code == "UNKNOWN_SOURCE_REF"


def test_position_refs_place_the_feature_and_are_not_unassigned():
    holes = feature(type="HOLE", params={"diameter": 6.6, "through": True},
                    source_refs=["features[0]", "dimensions[12]", "gdt[0]"],
                    position_refs=["dimensions[0]", "dimensions[1]", "dimensions[4]",
                                   "dimensions[5]", "dimensions[12]", "dimensions[99]"])  # fmt: skip
    result = check({"features": [holes]})
    f = result.part.features[0]
    # a source ref is not repeated as a position ref; a ref that does not exist is dropped
    assert f.location.position_refs == [
        "dimensions[0]",
        "dimensions[1]",
        "dimensions[4]",
        "dimensions[5]",
    ]
    assert not {"dimensions[0]", "dimensions[1]"} & set(result.part.unassigned_facts)
    assert any("position refs not in the verified data dropped: dimensions[99]" in n
               for n in result.notes)  # fmt: skip


def test_a_ref_given_as_source_and_position_is_a_position():
    """Lite (prompt v3) listed the hole positions in both lists."""
    holes = feature(type="HOLE", params={"diameter": 6.6},
                    source_refs=["features[0]", "dimensions[12]", "dimensions[0]", "dimensions[1]"],
                    position_refs=["dimensions[0]", "dimensions[1]", "dimensions[12]"])  # fmt: skip
    f = check({"features": [holes]}).part.features[0]
    assert f.location.position_refs == ["dimensions[0]", "dimensions[1]"]
    assert "dimensions[0]" not in f.source_refs and "dimensions[12]" in f.source_refs


def test_a_ref_a_param_needs_stays_a_source_ref():
    """40 is only in dimensions[9]: the pocket length needs it, so it is not moved."""
    pocket = feature(type="POCKET", params={"length": 40, "width": 20},
                     source_refs=["dimensions[9]", "dimensions[14]"],
                     position_refs=["dimensions[9]"])  # fmt: skip
    f = check({"features": [pocket]}).part.features[0]
    assert f.source_refs == ["dimensions[9]", "dimensions[14]"] and f.location.position_refs == []


def test_a_position_ref_never_makes_a_param_traceable():
    """60 is a position dimension, not the hole's size: citing it as a position does not let
    Gemini put it in params."""
    bad = feature(type="HOLE", params={"diameter": 60}, source_refs=["features[0]"],
                  position_refs=["dimensions[1]"])  # fmt: skip
    result = check({"features": [bad]})
    hole = result.part.features[0]
    assert hole.params.diameter is None and hole.confidence == "low"
    assert any(n.startswith(f"{hole.id} (HOLE): param diameter cleared") and "dimensions[1]" in n
               for n in result.notes)  # fmt: skip


def test_a_position_ref_traces_the_location_note():
    hole = feature(type="HOLE", params={"diameter": 10}, location_note="22 from left edge",
                   source_refs=["features[3]", "dimensions[26]"],
                   position_refs=["dimensions[20]"])  # fmt: skip
    f = check({"features": [hole]}).part.features[0]
    assert f.location.note == "22 from left edge" and f.confidence == "high"


def test_facts_linked_in_the_verified_data_are_attached():
    """The pocket cites only the Module 1 feature: its linked dimensions and finish follow."""
    pocket = feature(type="POCKET", params={"length": 40, "width": 20}, source_refs=["features[1]"])
    result = check({"features": [pocket]})
    f = result.part.features[0]
    assert {"dimensions[13]", "dimensions[14]", "dimensions[15]", "dimensions[16]",
            "surface_finish[0]"} <= set(f.source_refs)  # fmt: skip
    assert f.params.depth == 8  # the attached depth fact is then used
    assert [s.value for s in f.surface_finishes] == [1.6]
    assert any(n.startswith("F1 (POCKET): attached dimensions[13]") for n in result.notes)


def test_a_tolerance_linked_to_a_cited_dimension_is_attached():
    hole = feature(type="HOLE", params={"diameter": 10}, source_refs=["dimensions[26]"])
    f = check({"features": [hole]}).part.features[0]
    assert [t.fit_code for t in f.tolerances] == ["H7"]


def test_links_are_followed_through_a_dimension():
    """features[3] -> dimensions[26] -> tolerances[2]: the reamed hole gets its H7."""
    hole = feature(type="HOLE", params={"diameter": 10}, face="front", face_view="FRONT VIEW",
                   source_refs=["features[3]"])  # fmt: skip
    f = check({"features": [hole]}).part.features[0]
    assert "tolerances[2]" in f.source_refs
    assert [t.fit_code for t in f.tolerances] == ["H7"]


def test_a_link_shared_by_two_features_is_not_split():
    """Two features cite features[0]: its linked GD&T frame goes to neither automatically."""
    a = feature(
        type="HOLE", params={"diameter": 6.6}, source_refs=["features[0]", "dimensions[12]"]
    )
    b = feature(type="HOLE", params={"diameter": 6.6}, face="bottom", face_view="BOTTOM VIEW",
                source_refs=["features[0]", "dimensions[12]"])  # fmt: skip
    result = check({"features": [a, b]})
    assert all("gdt[0]" not in f.source_refs for f in result.part.features)
    assert "gdt[0]" in result.part.unassigned_facts


# ── 4 material ──────────────────────────────────────────────────────────────
def test_mounting_block_material_resolves():
    notes: list[str] = []
    m = resolve_material(VERIFIED, LOOKUP, notes)
    assert (m.material_code, m.candidates, notes) == ("AL_6061_T6", [], [])


def test_old_alias_only_lookup_failed_on_it():
    """The cause: 6061-T6 is not an alias and the family was not used."""
    assert resolve_material(VERIFIED, {"6061": "AL_6061_T6"}).material_code is not None  # now
    assert "6061T6" not in ALIASES and "ALUMINIUM6061T6" not in ALIASES


@pytest.mark.parametrize(
    "item, code, candidates, note",
    [
        # family + grade, matched on the material's common name
        ({"family": "aluminium", "grade": "6061-T6"}, "AL_6061_T6", [], None),
        # case, spaces and hyphens do not matter
        ({"family": "aluminium", "grade": "6082 t6"}, "AL_6082_T6", [], None),
        # another temper: found without it, with a note to check the temper
        ({"family": "aluminium", "grade": "6061-T4"}, "AL_6061_T6", [], "without its temper"),
        # the family narrows: an aluminium alias does not match a steel
        ({"family": "steel", "grade": "1050"}, None, [], None),
        # only the family, no shop alias for it -> every aluminium offered, none picked
        ({"family": "aluminium", "raw_text": "ALU"}, None,
         ["AL_1050", "AL_6061_T6", "AL_6082_T6"], "several"),
        # the shop's own alias for a bare family word still applies
        ({"family": "steel", "raw_text": "STEEL"}, "GENERIC_STEEL", [], None),
        # nothing known
        ({"family": "titanium", "grade": "Grade 5"}, None, [], None),
    ],
)  # fmt: skip
def test_material_resolution(item, code, candidates, note):
    notes: list[str] = []
    m = resolve_material({"material": [{"item_kind": "base_material", **item}]}, LOOKUP, notes)
    assert (m.material_code, m.candidates) == (code, candidates)
    assert (note is None and not notes) or (note and any(note in n for n in notes))


def test_several_matches_are_never_picked():
    two = {"material": [{"item_kind": "base_material", "grade": "C45", "raw_text": "6061"}]}
    notes: list[str] = []
    m = resolve_material(two, LOOKUP, notes)
    assert m.material_code is None and m.candidates == ["AL_6061_T6", "C45_QT"]
    assert "Pick one before confirming" in notes[0]


@pytest.mark.parametrize(
    "grade, bare",
    [("6061-T6", "6061"), ("7075-T651", "7075"), ("1050-H14", "1050"), ("6082 O", "6082"),
     ("C45+QT", "C45"), ("EN8", None), ("42CrMo4", None), ("H13", None), ("SS304", None)],
)  # fmt: skip
def test_strip_temper(grade, bare):
    assert strip_temper(grade) == bare


# ── minor: a fit code has no unit ───────────────────────────────────────────
def test_fit_code_has_no_unit_but_limits_do():
    result = check(LITE_ANSWER)
    reamed = next(f for f in by_type(result, "HOLE") if f.params.diameter == 10)
    assert [(t.fit_code, t.text_unit) for t in reamed.tolerances] == [("H7", None)]
    pocket = feature(type="POCKET", params={"width": 20}, source_refs=["dimensions[11]"])
    tol = check({"features": [pocket]}).part.features[0].tolerances
    assert [(t.text, t.text_unit) for t in tol] == [("+0.1/0", "mm")]


# ── turned types on a milled part (found on the rerun with prompt v3) ───────
BLOCK_BOX = {
    "x": 80,
    "y": 50,
    "z": 30,
    "source_refs": ["dimensions[3]", "dimensions[7]", "dimensions[17]"],
}
BORE = feature(type="ID_BORE", params={"diameter": 10, "depth": 20}, face="front",
               face_view="FRONT VIEW", source_refs=["features[3]", "dimensions[26]", "dimensions[27]"])  # fmt: skip


def test_a_turned_bore_on_a_milled_block_is_flagged_not_retyped():
    result = check({"bounding_box": BLOCK_BOX, "features": [BORE]})
    assert result.part.bounding_box is not None
    f = result.part.features[0]
    assert (f.type, f.confidence) == ("ID_BORE", "low")
    assert any(
        "the part looks milled" in n and "change the type to HOLE" in n for n in result.notes
    )


def test_a_turned_bore_on_a_turned_part_is_not_flagged():
    od = feature(type="OD_CYLINDER", params={"diameter": 50, "length": 80}, face="unknown",
                 face_view=None, source_refs=["dimensions[7]", "dimensions[3]"])  # fmt: skip
    with_od = check({"bounding_box": BLOCK_BOX, "features": [BORE, od]})
    assert with_od.part.features[0].confidence == "high"
    on_round = check({"bounding_box": BLOCK_BOX | {"x": 50, "y": 50}, "features": [BORE]})
    assert on_round.part.bounding_box is not None
    assert on_round.part.features[0].confidence == "high"


def test_the_prompt_marks_turned_types():
    from app.services.part_model.structuring import feature_type_table

    table = feature_type_table()
    assert "- ID_BORE (Internal bore (turned)) [turned]:" in table
    assert "- HOLE (Plain hole): required" in table


# ── the real answer to prompt v3 (lite, temperature 0, 17 Dec 2026) ─────────
def test_lite_v3_answer_end_to_end():
    answer = json.loads(
        (FIXTURES / "mounting_block_lite_v3_answer.json").read_text(encoding="utf-8")
    )
    result = check(answer)
    got = {
        (f.type, f.params.diameter or f.params.thread_designation or f.params.width or f.params.size):
        (f.quantity, f.location.face, f.params.depth, f.confidence)
        for f in result.part.features
    }  # fmt: skip
    assert got == {
        ("HOLE", 6.6): (4, "top", None, "high"),
        ("POCKET", 20): (1, "top", 8, "high"),
        ("THREADED_HOLE", "M6x1.0-6H"): (2, "front", 12, "high"),  # the Ø5 drill merged in
        ("ID_BORE", 10): (1, "front", 20, "low"),  # turned type on a block: flagged
        ("SLOT", 12): (1, "front", None, "high"),  # its 6 is a "length" fact: not a depth
        ("CHAMFER_EDGE", 1): (1, "unknown", None, "medium"),
    }
    tapped = by_type(result, "THREADED_HOLE")[0]
    assert {"dimensions[24]", "dimensions[25]"} <= set(tapped.source_refs)
    holes = result.part.features[0]
    assert holes.location.position_refs == [f"dimensions[{i}]" for i in (0, 1, 2, 4, 5, 6)]
    assert result.part.material.material_code == "AL_6061_T6"
    assert len(result.part.unassigned_facts) == 19 and not result.rejected_features
    assert len(result.part.features) == 6


# ── the face a feature opens onto (slot regression on the v3 rerun) ─────────
SLOT = feature(type="SLOT", params={"width": 12}, source_refs=["features[4]", "dimensions[19]"])


@pytest.mark.parametrize(
    "view, edge, face",
    [("FRONT VIEW", None, "front"), ("FRONT VIEW", "bottom", "bottom"),
     ("FRONT VIEW", "left", "left"), ("TOP VIEW", "bottom", "front"), ("TOP VIEW", "top", "back"),
     ("RIGHT VIEW", "left", "front"), ("RIGHT VIEW", "right", "back"),
     ("LEFT VIEW", "right", "front"), ("BOTTOM VIEW", "top", "front"),
     ("REAR VIEW", "left", "right"), ("SECTION A-A", "bottom", None)],
)  # fmt: skip
def test_a_face_is_read_from_a_view_or_its_edge(view, edge, face):
    assert enrich.read_face(view, edge) == face


def test_the_slot_cut_into_the_bottom_edge_of_the_front_view_is_on_the_bottom():
    """This drawing's slot: seen as a notch in the bottom edge of the FRONT VIEW."""
    ok = check({"features": [SLOT | {"face": "bottom", "face_view": "FRONT VIEW",
                                     "face_view_edge": "bottom"}]})  # fmt: skip
    f = ok.part.features[0]
    assert (f.location.face, f.location.view, f.location.view_edge, f.confidence) == (
        "bottom", "FRONT VIEW", "bottom", "high")  # fmt: skip


def test_the_slot_called_front_while_it_opens_at_the_bottom_edge_is_low():
    """The v3 mistake, if Gemini says where it sees the slot: front != bottom edge."""
    bad = check({"features": [SLOT | {"face": "front", "face_view": "FRONT VIEW",
                                      "face_view_edge": "BOTTOM"}]})  # fmt: skip
    assert bad.part.features[0].confidence == "low"
    assert any("(FRONT VIEW, bottom edge -> bottom)" in n for n in bad.notes)


def test_an_unknown_edge_word_is_no_edge():
    f = check({"features": [SLOT | {"face": "front", "face_view": "FRONT VIEW",
                                    "face_view_edge": "underneath"}]}).part.features[0]  # fmt: skip
    assert f.location.view_edge is None and f.confidence == "high"


def test_the_prompt_says_the_face_is_where_the_tool_enters():
    from app.services.part_model.structuring import load_system_prompt

    prompt = load_system_prompt()
    assert "the face the tool enters from" in prompt and "`face_view_edge`" in prompt


# ── tap drill in the thread's callout ──────────────────────────────────────
TAPPED = feature(type="THREADED_HOLE", params={"thread_designation": "M6x1.0-6H"}, face="front",
                 face_view="FRONT VIEW", source_refs=["features[2]", "threads[0]"])  # fmt: skip
DRILL = feature(type="HOLE", params={"diameter": 5, "depth": 15}, face="front",
                face_view="FRONT VIEW", source_refs=["features[2]", "dimensions[24]", "dimensions[25]"])  # fmt: skip


def test_the_drill_of_a_thread_is_merged_into_it():
    result = check({"features": [TAPPED, DRILL]})
    assert [f.type for f in result.part.features] == ["THREADED_HOLE"]
    f = result.part.features[0]
    assert {"dimensions[24]", "dimensions[25]"} <= set(f.source_refs)
    assert f.params.depth == 12 and f.quantity == 2  # thread depth, not the drill's 15
    assert any(n.startswith("F1 (THREADED_HOLE): the HOLE Ø5 depth 15 (features[2], dimensions[24], "
                            "dimensions[25]) in the same callout is its tap drill") for n in result.notes)  # fmt: skip
    assert "dimensions[24]" not in result.part.unassigned_facts


def test_the_drill_is_merged_in_any_order_and_through_links():
    """Drill and thread cite only their own facts (no DRILL text among them); both are linked
    to the same Module 1 callout (features[2])."""
    drill = DRILL | {"source_refs": ["dimensions[24]", "dimensions[25]"]}
    result = check({"features": [drill, TAPPED | {"source_refs": ["threads[0]"]}]})
    assert [f.type for f in result.part.features] == ["THREADED_HOLE"]
    assert result.part.features[0].id == "F1"


def test_a_drill_named_in_the_thread_text_is_merged():
    """No Module 1 links: the thread fact's own text says DRILL Ø5."""
    verified = copy.deepcopy(VERIFIED)
    for d in verified["dimensions"]:
        d.pop("feature_ref", None)
    verified["threads"][0].pop("feature_ref", None)
    verified["threads"][0]["raw_text"] = "M6x1.0-6H x 12 DEEP, DRILL Ø5 x 15 DEEP"
    tapped = TAPPED | {"source_refs": ["threads[0]"]}
    drill = DRILL | {"source_refs": ["dimensions[24]", "dimensions[25]"]}
    result = check({"features": [tapped, drill]}, verified)
    assert [f.type for f in result.part.features] == ["THREADED_HOLE"]
    # nothing links them here: the drill's facts are kept only by the merge
    assert result.part.features[0].source_refs == ["threads[0]", "dimensions[24]", "dimensions[25]"]


@pytest.mark.parametrize(
    "hole",
    [
        # bigger than the thread: not its tap drill (the Ø6.6 holes)
        feature(type="HOLE", params={"diameter": 6.6}, source_refs=["features[0]", "dimensions[12]"]),
        # another callout, smaller: still a hole of its own
        feature(type="HOLE", params={"diameter": 5}, source_refs=["dimensions[24]"]) | {
            "source_refs": ["features[3]", "dimensions[24]"], "params": {"diameter": 5}},
    ],
)  # fmt: skip
def test_a_hole_of_another_callout_is_not_merged(hole):
    verified = copy.deepcopy(VERIFIED)
    verified["dimensions"][24].pop("feature_ref")  # Ø5 no longer linked to the thread
    result = check({"features": [TAPPED, hole]}, verified)
    assert sorted(f.type for f in result.part.features) == ["HOLE", "THREADED_HOLE"]


def test_a_hole_in_the_callout_but_not_smaller_than_the_thread_is_kept():
    big = feature(type="HOLE", params={"diameter": 6}, source_refs=["features[2]", "threads[0]"])
    result = check({"features": [TAPPED, big]})
    assert sorted(f.type for f in result.part.features) == ["HOLE", "THREADED_HOLE"]


def test_a_drill_matching_two_threads_is_left_alone():
    second = TAPPED | {"face": "back", "face_view": "REAR VIEW"}
    result = check({"features": [TAPPED, second, DRILL]})
    assert sorted(f.type for f in result.part.features) == [
        "HOLE",
        "THREADED_HOLE",
        "THREADED_HOLE",
    ]


# ── the real answer to prompt v4 (lite, temperature 0, 22 Dec 2026), with the slot's 6
#    relabelled as a depth, as the user did in verification ─────────────────
def test_lite_v4_answer_end_to_end():
    verified = copy.deepcopy(VERIFIED)
    verified["dimensions"][28]["dim_type"] = "depth"
    answer = json.loads(
        (FIXTURES / "mounting_block_lite_v4_answer.json").read_text(encoding="utf-8")
    )
    result = check(answer, verified)
    got = [
        (f.type, f.quantity, f.location.face, f.params.depth, f.confidence)
        for f in result.part.features
    ]
    assert got == [
        ("HOLE", 4, "top", None, "high"),
        ("POCKET", 1, "top", 8, "high"),
        ("THREADED_HOLE", 2, "front", 12, "high"),  # tap drill Ø5 x 15 inside it
        ("HOLE", 1, "front", 20, "high"),  # Ø10 H7: a HOLE now, not ID_BORE
        ("SLOT", 1, "bottom", 6, "high"),  # FRONT VIEW, bottom edge
    ]
    slot = result.part.features[4]
    assert (slot.location.view, slot.location.view_edge) == ("FRONT VIEW", "bottom")
    assert "dimensions[18]" in slot.location.position_refs  # the 34
    assert {"dimensions[24]", "dimensions[25]"} <= set(result.part.features[2].source_refs)
    assert "dimensions[30]" in result.part.unassigned_facts  # lite left the chamfer out


# ── projection (third round) ────────────────────────────────────────────────
def with_projection(text):
    verified = copy.deepcopy(VERIFIED)
    for m in verified["metadata"]:
        if m["key"] == "projection":
            if text is None:
                verified["metadata"].remove(m)
            else:
                m["raw_text"] = text
            break
    return verified


@pytest.mark.parametrize(
    "text, projection",
    [("THIRD ANGLE", "third"), ("3rd angle projection", "third"), ("Third-Angle", "third"),
     ("ISO E", "first"), ("FIRST ANGLE PROJECTION", "first"), ("1ST ANGLE", "first"),
     ("ISO A", "third"), ("first / third angle", None), ("SCALE 2:1", None), (None, None)],
)  # fmt: skip
def test_projection_from_the_title_block(text, projection):
    assert facts.projection(with_projection(text)) == projection


@pytest.mark.parametrize("view", ["top", "bottom", "right", "left"])
def test_the_edge_nearest_the_front_view_flips_with_the_projection(view):
    """The rule as given: third angle, the top view is above the front view and its edge
    nearest the front view is the FRONT face; first angle, it is below and that edge is the
    BACK face; side views flip the same way. The edge read on the sheet is the same picture
    edge in both; which edge is NEAREST the front view is what changes."""
    third, first = enrich.nearest_edge(view, "third"), enrich.nearest_edge(view, "first")
    assert third != first
    assert enrich.read_face(f"{view} view", third) == "front"
    assert enrich.read_face(f"{view} view", first) == "back"


def test_the_layout_matches_the_standard():
    assert (
        enrich.PLACEMENT["third"]["top"] == "above" and enrich.PLACEMENT["first"]["top"] == "below"
    )
    assert (
        enrich.PLACEMENT["third"]["right"] == "right"
        and enrich.PLACEMENT["first"]["right"] == "left"
    )


def test_gemini_is_told_the_projection():
    from app.services.part_model.structuring import build_contents

    third = build_contents([], VERIFIED)[0]
    assert third.startswith("PROJECTION: third angle") and "the TOP VIEW is above it" in third
    first = build_contents([], with_projection("FIRST ANGLE"))[0]
    assert first.startswith("PROJECTION: first angle") and "the TOP VIEW is below it" in first
    assert "the RIGHT VIEW is left it" in first
    assert build_contents([], with_projection(None))[0].startswith("PROJECTION: not given")


# a feature read at the edge of the TOP VIEW nearest the front view, in each projection
NOTCH = feature(type="SLOT", params={"width": 12}, source_refs=["features[4]", "dimensions[19]"],
                face_view="TOP VIEW")  # fmt: skip


@pytest.mark.parametrize(
    "projection, edge, face",
    [("THIRD ANGLE", "bottom", "front"), ("FIRST ANGLE", "top", "back")],
)  # fmt: skip
def test_an_edge_face_is_checked_in_both_projections(projection, edge, face):
    verified = with_projection(projection)
    good = check({"features": [NOTCH | {"face": face, "face_view_edge": edge}]}, verified)
    assert good.part.features[0].confidence == "high"
    wrong = "back" if face == "front" else "front"
    bad = check({"features": [NOTCH | {"face": wrong, "face_view_edge": edge}]}, verified)
    assert bad.part.features[0].confidence == "low"


@pytest.mark.parametrize(
    "view", ["TOP VIEW", "RIGHT VIEW", "LEFT VIEW", "BOTTOM VIEW", "REAR VIEW"]
)
def test_projection_unknown_no_face_from_a_top_or_side_view_edge(view):
    verified = with_projection(None)
    result = check({"features": [NOTCH | {"face": "front", "face_view": view,
                                          "face_view_edge": "bottom"}]}, verified)  # fmt: skip
    f = result.part.features[0]
    assert (f.location.face, f.confidence) == ("front", "medium")  # not low, not high: unchecked
    assert any("projection is not known" in n for n in result.notes)


def test_projection_unknown_still_checks_the_front_view():
    """The front view is the same view in both projections: its edges are still checked."""
    verified = with_projection(None)
    ok = check({"features": [SLOT | {"face": "bottom", "face_view": "FRONT VIEW",
                                     "face_view_edge": "bottom"}]}, verified)  # fmt: skip
    assert ok.part.features[0].confidence == "high"
    bad = check({"features": [SLOT | {"face": "front", "face_view": "FRONT VIEW",
                                      "face_view_edge": "bottom"}]}, verified)  # fmt: skip
    assert bad.part.features[0].confidence == "low"


def test_projection_unknown_a_view_looked_into_is_still_checked():
    verified = with_projection(None)
    hole = feature(type="HOLE", params={"diameter": 10}, face="top", face_view="FRONT VIEW",
                   source_refs=["features[3]", "dimensions[26]"])  # fmt: skip
    assert check({"features": [hole]}, verified).part.features[0].confidence == "low"
