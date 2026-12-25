"""Module 2.5 Phase C: positions from what dimensions span, the overlap gate, recesses."""

import copy

import pytest

from app.schemas.part_model import AxialPosition, Feature, FeatureLocation, PartFeatures
from app.schemas.verification import PatchOperation
from app.services.part_model import axis, enrich
from app.services.part_model.gate import gate_issues, overlap_warnings
from app.services.part_model.patching import apply_part_patch
from tests.unit.test_part_model_structuring import ALIASES, check

# A sleeve, 100 long (99.9-100.1): left bore Ø40 0-20, middle bore Ø46 20-70 (wider than both
# neighbours: a recess), thread M45x1.5 70-88 (given only as a chain), right bore Ø44 88-100;
# outside Ø60 0-60 and Ø58 60-100.
EDGE = {"source": "drawing_area"}


def _dim(i, value, start=None, stop=None, **kw):
    d = {"id": f"d{i}", "dim_type": kw.pop("dim_type", "length"), "value": value, "unit": "mm",
         "raw_text": kw.pop("raw_text", f"{value:g}"), **EDGE, **kw}  # fmt: skip
    if start:
        d["span_from"], d["span_to"] = start, stop
    return d


SLEEVE = {
    "metadata": [], "material": [], "notes": [], "gdt": [], "surface_finish": [],
    "unclassified": [], "p1_check": {},
    "features": [
        {"id": "f1", "feature_type": "bore", "count": 1, "raw_text": "Ø40", **EDGE},
        {"id": "f2", "feature_type": "bore", "count": 1, "raw_text": "Ø46", **EDGE},
        {"id": "f3", "feature_type": "threaded_hole", "count": 1, "raw_text": "M45x1.5", **EDGE},
        {"id": "f4", "feature_type": "bore", "count": 1, "raw_text": "Ø44", **EDGE},
        {"id": "f5", "feature_type": "external_diameter", "count": 1, "raw_text": "Ø60", **EDGE},
        {"id": "f6", "feature_type": "external_diameter", "count": 1, "raw_text": "Ø58", **EDGE},
    ],
    "dimensions": [
        _dim(1, 100, "left_end", "right_end", raw_text="99.9-100.1"),
        _dim(2, 20, "left_end=f1:left=f5:left", "f1:right=f2:left"),
        _dim(3, 50, "f1:right=f2:left", "f2:right=f3:left"),
        _dim(4, 12, "f3:right=f4:left", "right_end=f4:right"),
        _dim(5, 40, "f5:right=f6:left", "right_end=f6:right"),
        _dim(6, 40, dim_type="diameter", feature_ref="f1"),
        _dim(7, 46, dim_type="diameter", feature_ref="f2"),
        _dim(8, 44, dim_type="diameter", feature_ref="f4"),
        _dim(9, 60, dim_type="diameter", feature_ref="f5"),
        _dim(10, 58, dim_type="diameter", feature_ref="f6"),
    ],
    "tolerances": [
        {"id": "t1", "tol_type": "limits", "upper": 100.1, "lower": 99.9, "dimension_ref": "d1",
         "raw_text": "99.9-100.1", **EDGE},
    ],
    "threads": [
        {"id": "th1", "standard": "ISO", "kind": "internal", "nominal_diameter": 45, "pitch": 1.5,
         "feature_ref": "f3", "raw_text": "M45x1.5", **EDGE},
    ],
}  # fmt: skip


def _turned(t, refs, params, axial=None):
    return {"type": t, "params": params, "face": "unknown", "source_refs": refs,
            "axial_position": axial, "confidence": "medium"}  # fmt: skip


GEMINI = {
    "bounding_box": {"x": 100, "y": 60, "z": 60, "source_refs": ["dimensions[0]", "dimensions[8]"]},
    "features": [
        _turned("ID_BORE", ["features[0]", "dimensions[5]"], {"diameter": 40, "through": True}),
        # Gemini's depth 40 is a real number of the facts, but not this bore's
        _turned("ID_BORE", ["features[1]", "dimensions[6]", "dimensions[4]"],
                {"diameter": 46, "depth": 40}, {"from_end": "left", "distance_mm": 40}),
        _turned("THREAD_ID", ["features[2]", "threads[0]", "dimensions[3]"],
                {"thread_designation": "M45x1.5"},
                {"from_end": "right", "distance_mm": 12}),
        _turned("ID_BORE", ["features[3]", "dimensions[7]"], {"diameter": 44}),
        _turned("OD_CYLINDER", ["features[4]", "dimensions[8]"], {"diameter": 60}),
        _turned("OD_CYLINDER", ["features[5]", "dimensions[9]"], {"diameter": 58}),
    ],
}  # fmt: skip


def _placed(verified=SLEEVE, output=GEMINI):
    return check(output, verified=verified)


def _by_type_dia(part, t, d):
    return next(f for f in part.features if f.type == t and (d is None or f.params.diameter == d))


def test_positions_and_lengths_come_from_the_spans():
    result = _placed()
    part = result.part
    left, middle = _by_type_dia(part, "ID_BORE", 40), _by_type_dia(part, "ID_BORE", 46)
    thread = _by_type_dia(part, "THREAD_ID", None)
    right = _by_type_dia(part, "ID_BORE", 44)
    od60, od58 = _by_type_dia(part, "OD_CYLINDER", 60), _by_type_dia(part, "OD_CYLINDER", 58)
    got = {
        f.id: (f.location.axial_position.from_end, f.location.axial_position.distance_mm,
               f.params.depth if f.params.depth is not None else f.params.length)
        for f in (left, middle, thread, right, od60, od58)
    }  # fmt: skip
    assert got[left.id] == ("left", 0, 20)
    assert got[middle.id] == ("left", 20, 50)  # Gemini's 40 / 40 replaced
    # always from the left end when the dimensions reach it; the depth from the chain
    assert got[thread.id] == ("left", 70, 18)
    assert got[right.id] == ("left", 88, 12)
    assert got[od60.id] == ("left", 0, 60)  # 100 - 40
    assert got[od58.id] == ("left", 60, 40)
    for f in (left, middle, thread, right, od60, od58):
        assert f.location.axial_position.basis == "dimensions"
    assert left.params.through is False  # it ends at 20, inside the part
    assert thread.location.axial_position.extent_formula == "100 - 20 - 50 - 12 mm = 18 mm"
    assert thread.location.axial_position.formula == "20 + 50 mm = 70 mm"
    assert middle.location.axial_position.formula == "20 mm = 20 mm"
    # the dimensions used place the features: they count as used
    assert "dimensions[2]" in middle.location.position_refs
    assert "dimensions[1]" not in part.unassigned_facts
    notes = " ".join(result.notes)
    assert (
        f"{middle.id} (ID_BORE): from the drawing's dimensions - 20 mm from the left end" in notes
    )
    assert "Gemini gave 40 mm from the left end" in notes and "it was 40 mm" in notes
    assert "Gemini gave 12 mm from the right end" in notes


def test_a_recess_is_found_and_no_overlap_blocks():
    part = _placed().part
    middle = _by_type_dia(part, "ID_BORE", 46)
    left = _by_type_dia(part, "ID_BORE", 40)
    thread = _by_type_dia(part, "THREAD_ID", None)
    assert [r.model_dump() for r in part.recesses] == [
        {
            "feature_id": middle.id,
            "diameter_mm": 46,
            "left": {"feature_id": left.id, "opening_mm": 40},
            # no bore under the thread: its nominal size
            "right": {"feature_id": thread.id, "opening_mm": 45},
        }
    ]
    codes = {i.code for i in gate_issues(part, None)}
    assert "AXIAL_OVERLAP" not in codes and overlap_warnings(part) == []


def test_dimensions_that_do_not_add_up_give_a_note_and_low_confidence():
    verified = copy.deepcopy(SLEEVE)
    verified["dimensions"][4]["value"] = 41  # the Ø58 length: 60 + 41 is not 100
    verified["dimensions"].append(  # the Ø60 length, as a reference dimension
        _dim(11, 60, "left_end=f5:left", "f5:right=f6:left", is_reference=True)
    )
    result = _placed(verified)
    assert any("does not agree with the other dimensions" in n for n in result.notes)
    assert {f.confidence for f in result.part.features if f.type == "OD_CYLINDER"} == {"low"}
    assert "AXIAL_OVERLAP" not in {i.code for i in gate_issues(result.part, None)}


def test_a_span_naming_a_missing_feature_or_reversed_is_not_used():
    verified = copy.deepcopy(SLEEVE)
    verified["dimensions"][2]["span_to"] = "f9:left"  # not a feature
    verified["dimensions"][3]["span_from"], verified["dimensions"][3]["span_to"] = (
        "right_end=f4:right",
        "f3:right=f4:left",
    )  # reversed
    part = _placed(verified).part
    middle = _by_type_dia(part, "ID_BORE", 46)
    assert middle.params.depth == 40  # Gemini's, nothing better from the dimensions
    assert middle.location.axial_position.basis == "dimensions"  # its start is still spanned


def _patch(part: PartFeatures, ops: list[dict]) -> PartFeatures:
    new, _ = apply_part_patch(
        part.model_dump(mode="json"),
        None,
        [PatchOperation(**o) for o in ops],
        verified=SLEEVE,
        material_codes=set(ALIASES.values()),
    )
    return new


def _index(part, f):
    return part.features.index(f)


def test_overlap_of_two_dimensioned_positions_blocks_with_both_names_and_what_to_change():
    part = _placed().part
    middle = _by_type_dia(part, "ID_BORE", 46)
    thread = _by_type_dia(part, "THREAD_ID", None)
    new = _patch(part, [{"op": "replace", "path": f"/features/{_index(part, middle)}/params/depth",
                         "value": 60}])  # fmt: skip
    blocks = [i for i in gate_issues(new, None) if i.code == "AXIAL_OVERLAP"]
    assert [i.feature_id for i in blocks] == [middle.id, thread.id]
    assert blocks[0].message == (
        f"{middle.id} (ID_BORE Ø46) and {thread.id} (THREAD_ID M45x1.5) both cover 70-80 mm from "
        "the left end, which cannot be: change the axial position or the depth of one of them "
        "(or its type or diameter, if it is misread)."
    )
    assert new.recesses == []  # its right side now meets nothing
    # the position itself was not changed: still from the dimensions
    assert new.features[_index(part, middle)].location.axial_position.basis == "dimensions"


def test_a_position_sent_back_unchanged_keeps_its_basis_and_a_changed_one_is_the_reviewers():
    part = _placed().part
    i = _index(part, _by_type_dia(part, "ID_BORE", 46))
    plain = {"from_end": "left", "distance_mm": 20}  # what the screen sends: no basis
    same = _patch(part, [{"op": "replace", "path": f"/features/{i}/location/axial_position",
                          "value": plain}])  # fmt: skip
    kept = same.features[i].location.axial_position
    assert (kept.basis, kept.formula) == ("dimensions", "20 mm = 20 mm")
    assert same.features[i].user_edited is False
    forged = _patch(part, [{"op": "replace", "path": f"/features/{i}/location/axial_position",
                            "value": {**plain, "distance_mm": 25, "basis": "dimensions"}}])  # fmt: skip
    moved = forged.features[i].location.axial_position
    assert (moved.basis, moved.formula, moved.distance_mm) == ("reviewer", None, 25)
    assert moved.extent_formula == part.features[i].location.axial_position.extent_formula


# ── the overlap gate on hand-built parts ─────────────────────────────────────
def _f(fid, t, params, end="left", dist=0.0, basis="dimensions"):
    axial = None if end is None else AxialPosition(from_end=end, distance_mm=dist, basis=basis)
    return Feature(id=fid, type=t, params=params, location=FeatureLocation(
        face="unknown", axial_position=axial), confidence="high", origin="user")  # fmt: skip


def _part(*features):
    return PartFeatures(bounding_box={"x": 100, "y": 60, "z": 60}, features=list(features))


def _codes(part):
    return (
        [i.code for i in gate_issues(part, None) if i.code.startswith("AXIAL_OVERLAP")],
        [i.code for i in overlap_warnings(part)],
    )


@pytest.mark.parametrize(
    "bore, blocked",
    [
        (43.5, False),  # the tap drill / minor diameter of M45x1.5: the bore it is cut in
        (43.16, False),  # down to d3 = 45 - 1.226869 x 1.5
        (47, True),  # a different diameter over the same stretch
        (42.5, True),  # below the thread's profile: not what it is cut on
    ],
)
def test_an_internal_thread_and_the_bore_it_is_cut_in_are_no_overlap(bore, blocked):
    part = _part(
        _f("F1", "THREAD_ID", {"thread_designation": "M45x1.5", "depth": 20}, dist=10),
        _f("F2", "ID_BORE", {"diameter": bore, "depth": 30}, dist=0),
    )
    assert _codes(part) == ((["AXIAL_OVERLAP"] * 2, []) if blocked else ([], []))


@pytest.mark.parametrize("od, blocked", [(44.97, False), (45.0, False), (50, True)])
def test_an_external_thread_and_the_diameter_it_is_cut_on_are_no_overlap(od, blocked):
    part = _part(
        _f("F1", "THREAD_OD", {"thread_designation": "M45x1.5", "length": 20}, end="right"),
        _f("F2", "OD_CYLINDER", {"diameter": od, "length": 40}, end="right"),
    )
    assert _codes(part) == ((["AXIAL_OVERLAP"] * 2, []) if blocked else ([], []))


def test_a_thread_whose_pitch_is_not_written_only_warns():
    part = _part(
        _f("F1", "THREAD_ID", {"thread_designation": "M45", "depth": 20}),
        _f("F2", "ID_BORE", {"diameter": 43.5, "depth": 30}),
    )
    assert _codes(part) == ([], ["AXIAL_OVERLAP_UNCERTAIN"] * 2)
    assert "cannot be told" in overlap_warnings(part)[0].message


@pytest.mark.parametrize("basis", ["model", None])
def test_an_overlap_with_a_guessed_or_unknown_position_only_warns(basis):
    guessed = (
        _f("F2", "ID_BORE", {"diameter": 50, "depth": 30}, basis=basis)
        if basis
        else _f("F2", "ID_BORE", {"diameter": 50, "through": True}, end=None)
    )
    part = _part(_f("F1", "ID_BORE", {"diameter": 40, "depth": 20}, basis="reviewer"), guessed)
    assert _codes(part) == ([], ["AXIAL_OVERLAP_UNCERTAIN"] * 2)
    assert "the position of F2 is only the model's reading" in overlap_warnings(part)[0].message


def test_reviewer_positions_block_and_inside_and_outside_never_clash():
    part = _part(
        _f("F1", "ID_BORE", {"diameter": 40, "depth": 20}, basis="reviewer"),
        _f("F2", "ID_BORE", {"diameter": 42, "depth": 20}, dist=10, basis="reviewer"),
        _f("F3", "OD_CYLINDER", {"diameter": 60, "length": 100}),
        _f("F4", "GROOVE_ID", {"diameter": 44, "width": 3, "depth": 2}, dist=5),
    )
    issues = [i for i in gate_issues(part, None) if i.code == "AXIAL_OVERLAP"]
    assert [i.feature_id for i in issues] == ["F1", "F2"]
    assert "10-20 mm from the left end" in issues[0].message


def test_no_recess_when_open_to_an_end_or_placed_by_the_model():
    open_left = _part(
        _f("F1", "ID_BORE", {"diameter": 46, "depth": 20}),
        _f("F2", "ID_BORE", {"diameter": 40, "depth": 30}, dist=20),
    )
    assert axis.recesses(open_left) == []
    guessed = _part(
        _f("F1", "ID_BORE", {"diameter": 40, "depth": 20}),
        _f("F2", "ID_BORE", {"diameter": 46, "depth": 30}, dist=20, basis="model"),
        _f("F3", "ID_BORE", {"diameter": 40, "depth": 50}, dist=50),
    )
    assert axis.recesses(guessed) == []


def test_the_opening_through_a_thread_is_the_bore_it_is_cut_in():
    part = _part(
        _f("F1", "ID_BORE", {"diameter": 40, "depth": 20}),
        _f("F2", "ID_BORE", {"diameter": 44, "depth": 30}, dist=20),
        _f("F3", "THREAD_ID", {"thread_designation": "M45x1.5", "depth": 50}, dist=50),
        _f("F4", "ID_BORE", {"diameter": 43.5, "depth": 50}, dist=50),  # its tap drill
    )
    # 44 is under the thread's nominal 45 but over the 43.5 a tool passes through
    assert [
        (r.feature_id, r.right.feature_id, r.right.opening_mm) for r in axis.recesses(part)
    ] == [("F2", "F3", 43.5)]


@pytest.mark.parametrize(
    "text, size",
    [
        ("M24x2", (24.0, 2.0)),
        ("M24 x 2 - 6H", (24.0, 2.0)),
        ("M10", (10.0, None)),
        ("2-7/8-12 UN-2B", (73.025, 25.4 / 12)),
        ("3/8-16 UNC-2B", (9.525, 25.4 / 16)),
        ("#10-32 UNF", (0.19 * 25.4, 25.4 / 32)),
        ("1-8 UNC", (25.4, 25.4 / 8)),
        ("G1/2", None),
    ],
)
def test_thread_size(text, size):
    got = axis.thread_size(text)
    assert got == size if size is None else got == pytest.approx(size)


def test_an_external_threads_extent_is_its_length():
    # it was read from `depth`, which an external thread does not have: never checked
    notes: list[str] = []
    f = _f("F1", "THREAD_OD", {"thread_designation": "M45x1.5", "length": 120})
    enrich.check_geometry([f], _part(f).bounding_box, notes)
    assert any("length 120 mm is longer than the part (100 mm)" in n for n in notes)


def test_only_the_right_end_reached_or_no_end_reached():
    verified = copy.deepcopy(SLEEVE)
    for i in (0, 1, 4):  # keep the 50 (no end reached) and the 12 (from the right end)
        verified["dimensions"][i].pop("span_from")
        verified["dimensions"][i].pop("span_to")
    part = _placed(verified).part
    right = _by_type_dia(part, "ID_BORE", 44)
    middle = _by_type_dia(part, "ID_BORE", 46)
    a = right.location.axial_position
    assert (a.from_end, a.distance_mm, a.basis, right.params.depth) == (
        "right",
        0,
        "dimensions",
        12,
    )
    m = middle.location.axial_position
    # its length is known from the 50, but nothing places it: Gemini's position stays
    assert (m.basis, m.distance_mm, middle.params.depth) == ("model", 40, 50)
    assert m.extent_formula == "50 mm = 50 mm"


def test_the_warning_names_every_guessed_position():
    part = _part(
        _f("F1", "ID_BORE", {"diameter": 40, "depth": 20}, basis="model"),
        _f("F2", "ID_BORE", {"diameter": 50, "depth": 30}, basis="model"),
    )
    assert "the positions of F1 and F2 are only the model's reading" in (
        overlap_warnings(part)[0].message
    )
