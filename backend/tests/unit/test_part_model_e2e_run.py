"""
Module 2.5: the fixes after the end-to-end run on c2p_db (bush, locknut, mounting block).
The fixtures are the three drawings' real verified snapshots and Gemini lite answers as
stored; every rule tested here is general - the drawings are only examples, and each rule
also has a test on made-up data.

1. a param number in no cited fact but in another verified fact: param cleared, feature kept
   (confidence low, the note names the fact); a number in no verified fact: cleared too;
2. quantity from "NX" in any feature / thread / note the feature cites or is linked to;
3. impossible geometry (overlapping outside diameters, a bore not smaller than its OD, a
   feature longer or larger than the part): confidence low + a note, never a gate block;
4. the view (and view edge) required in Gemini's schema;
5. the bounding box (so the stock) at the upper limit of a toleranced size;
6. N grades (ISO 1302) converted to Ra by the table, the "N8" text kept;
plus the prompt rule: one callout -> one feature.
"""

import copy
import json
from pathlib import Path

import pytest

from app.schemas.part_model import BoundingBox, Feature, PartFeatures, Stock
from app.services.part_model import enrich, facts, stock, structuring
from app.services.part_model.gate import gate_issues
from app.services.part_model.material import MaterialLookup
from app.services.part_model.structuring import check_output

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


BUSH_V2, BUSH_V2_ANSWER = load("bush_verified_v2"), load("bush_lite_v2_answer")
BUSH_V3, BUSH_V3_ANSWER = load("bush_verified_v3"), load("bush_lite_v3_answer")
LOCKNUT, LOCKNUT_ANSWER = load("locknut_verified"), load("locknut_lite_answer")
BLOCK, BLOCK_ANSWER = load("mounting_block_e2e_verified"), load("mounting_block_e2e_lite_answer")
LOOKUP = MaterialLookup(
    aliases={"STEEL": "GENERIC_STEEL"},
    materials=[{"material_code": "GENERIC_STEEL", "category": "carbon_steel",
                "common_name": "Steel (unspecified grade)"}],
)  # fmt: skip


def check(answer, verified):
    return check_output(copy.deepcopy(answer), verified, LOOKUP)


def of_type(result, t):
    return [f for f in result.part.features if f.type == t]


def notes_of(result, feature_id):
    return [n for n in result.notes if n.startswith(f"{feature_id} (")]


def turned(fid, type_, params, end="left", at=0.0, refs=("dimensions[0]",)):
    return Feature.model_validate(
        {"id": fid, "type": type_, "params": params, "source_refs": list(refs),
         "confidence": "high",
         "location": {"face": "unknown", "axial_position": {"from_end": end, "distance_mm": at}}}
    )  # fmt: skip


BUSH_BOX = BoundingBox(x=64, y=64, z=76, source_refs=["dimensions[0]", "dimensions[2]"])


# ── 1. a number from a fact the feature does not cite ────────────────────────
def test_locknut_keeps_its_od_bore_and_grooves():
    """Run: the OD, the bore and the 19X grooves were rejected over 216.916 / 88.8746 - numbers
    of facts they did not cite (the overall length, the other OD). The bore's diameter 76.2
    is d3's value 3.0 in, an edit whose text still reads 2.766-2.770: cleared too."""
    result = check(LOCKNUT_ANSWER, LOCKNUT)
    assert result.rejected_features == []
    od = next(f for f in of_type(result, "OD_CYLINDER") if f.params.diameter == 89.5096)
    bore = next(f for f in of_type(result, "ID_BORE") if "dimensions[2]" in f.source_refs)
    assert bore.params.diameter is None
    assert any("param diameter cleared" in n and "76.2 comes from dimensions[2] (its value 3 "
               "is not in its own text" in n and n.endswith("Enter the diameter.")
               for n in notes_of(result, bore.id))  # fmt: skip
    groove = of_type(result, "GROOVE_OD")[0]
    assert od.params.length is None and od.confidence == "low"
    assert bore.params.depth is None and bore.confidence == "low"
    assert groove.params.max_diameter is None and groove.confidence == "low"
    assert any("param length cleared" in n and "216.916 is not in the facts it cites but in "
               "dimensions[7] ('8.54-8.56 [216.8-217.2]')" in n and n.endswith("Enter the length.")
               for n in notes_of(result, od.id))  # fmt: skip
    assert any("param max_diameter cleared" in n and "dimensions[12]" in n
               for n in notes_of(result, groove.id))  # fmt: skip


def test_a_cleared_required_param_is_asked_by_the_gate():
    result = check(LOCKNUT_ANSWER, LOCKNUT)
    od = next(f for f in of_type(result, "OD_CYLINDER") if f.params.diameter == 89.5096)
    issues = gate_issues(result.part, None)
    assert any(i.code == "PARAM_MISSING" and i.feature_id == od.id and "length" in i.message
               for i in issues)  # fmt: skip


def test_a_number_in_no_verified_fact_is_cleared_too():
    answer = copy.deepcopy(LOCKNUT_ANSWER)
    answer["features"][0]["params"]["length"] = 123.456
    result = check(answer, LOCKNUT)
    assert result.rejected_features == []
    od = next(f for f in of_type(result, "OD_CYLINDER") if f.params.diameter == 89.5096)
    assert od.params.length is None and od.confidence == "low"
    assert any("param length cleared" in n and "123.456 is not in any verified fact" in n
               for n in notes_of(result, od.id))  # fmt: skip


def test_a_thread_size_from_another_callout_is_cleared():
    """A thread size whose numbers are only in another feature's thread fact."""
    hole = {"type": "THREADED_HOLE", "params": {"thread_designation": "M6x1.0"},
            "face": "unknown", "source_refs": ["features[3]"], "confidence": "high"}  # fmt: skip
    result = check({"features": [hole]}, BLOCK)
    f = result.part.features[0]
    assert f.params.thread_designation is None and f.confidence == "low"
    assert any("param thread_designation cleared" in n and "threads[0]" in n
               for n in result.notes)  # fmt: skip


def test_a_thread_size_traced_through_the_text_as_written():
    """A thread size is a designation as written: its numbers may be only in the drawing's
    own text of another fact (an inch thread fact converted to mm keeps its text out of the
    mm numbers). Still a number of the drawing: cleared, not rejected."""
    verified = copy.deepcopy(LOCKNUT)
    verified["threads"][0]["depth"] = 0.5  # converted to mm, so its raw text is not read in mm
    verified["features"][2]["raw_text"] = "3 X TAP THRU EQUALLY SPACED"
    cbore = {"type": "COUNTERBORED_HOLE", "params": {"thread_designation": "3/8-16 UNC-2B"},
             "face": "unknown", "source_refs": ["dimensions[23]"], "confidence": "medium"}  # fmt: skip
    result = check({"features": [cbore]}, verified)
    assert result.rejected_features == []
    f = result.part.features[0]
    assert f.params.thread_designation is None and f.confidence == "low"
    assert any("param thread_designation cleared" in n and "threads[0]" in n
               for n in result.notes)  # fmt: skip


def test_every_kept_number_is_in_a_cited_fact():
    """Clearing keeps the rule that a value is traceable to the facts the feature cites."""
    for answer, verified in ((LOCKNUT_ANSWER, LOCKNUT), (BUSH_V3_ANSWER, BUSH_V3),
                             (BUSH_V2_ANSWER, BUSH_V2), (BLOCK_ANSWER, BLOCK)):  # fmt: skip
        mm = facts.in_mm(verified)
        for f in check(answer, verified).part.features:
            allowed = facts.numbers_of(mm, f.source_refs)
            for name, value in f.params.model_dump(exclude_none=True).items():
                if isinstance(value, float):
                    assert facts.number_key(value) in allowed, (f.id, name, value)


def test_link_ids_are_not_numbers_of_the_drawing():
    """dimension_ref "d8" once made an 8 traceable (bush: ra 8 accepted on Ø55)."""
    assert facts.numbers_in({"id": "t5", "dimension_ref": "d8", "upper": 0.0, "lower": -0.1}) == {
        0.0,
        0.1,
    }
    assert facts.numbers_in({"feature_ref": "f19", "raw_text": "Ø64", "value": 64}) == {64.0}


# ── 2. quantity from NX ──────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "text, counts",
    [
        ("19X GROOVES", [19]),
        ("4 x Ø6.6 THRU", [4]),
        ("3 X 3/8-16 UNC-2B TAP THRU EQUALLY SPACED", [3]),
        ("2X M6x1.0-6H x 12 DEEP", [2]),
        ("Ø6.6 THRU 4X", [4]),
        ("8× M5", [8]),
        ("0.5 x 45°", []),
        ("2 x 45°", []),
        (".03 X 45° 3 PLACES", []),
        ("BREAK CORNERS .01 - .02 X 45°", []),
        ("40 x 20", []),
        ("M6x1.0", []),
        ("POCKET 40 x 20 x 8 DEEP", []),
        ("", []),
    ],
)
def test_counts_in_text(text, counts):
    assert enrich.counts_in_text(text) == counts


def test_the_locknut_grooves_get_19():
    groove = of_type(check(LOCKNUT_ANSWER, LOCKNUT), "GROOVE_OD")[0]
    assert groove.quantity == 19


def test_a_count_in_a_linked_callout_wins_over_count_1():
    """The groove cites only its width dimension; that dimension is linked (feature_ref) to the
    Module 1 feature "19X GROOVES", whose count Module 1 left at 1."""
    verified = copy.deepcopy(LOCKNUT)
    verified["features"][7]["count"] = 1
    verified["dimensions"][13]["feature_ref"] = verified["features"][7]["id"]
    groove = {"type": "GROOVE_OD", "params": {"width": 1.524}, "face": "unknown",
              "source_refs": ["dimensions[13]"], "confidence": "medium"}  # fmt: skip
    result = check({"features": [groove]}, verified)
    f = result.part.features[0]
    assert f.quantity == 19
    assert any("quantity 19 from features[7]" in n for n in notes_of(result, f.id))


def test_a_count_in_a_cited_note():
    verified = copy.deepcopy(BLOCK)
    verified["notes"] = [*verified.get("notes", []), {"id": "nx", "raw_text": "6X Ø6.6 THRU"}]
    hole = {"type": "HOLE", "params": {"diameter": 6.6}, "face": "unknown",
            "source_refs": [f"notes[{len(verified['notes']) - 1}]"],
            "confidence": "medium"}  # fmt: skip
    result = check({"features": [hole]}, verified)
    assert result.part.features[0].quantity == 6
    assert any("quantity 6 from notes[3] (6X)" in n for n in result.notes)


def test_a_count_through_a_linked_dimension():
    """The block's Ø6.6 dimension is linked (feature_ref) to "4X Ø6.6 THRU": a hole citing only
    the dimension still gets 4."""
    hole = {"type": "HOLE", "params": {"diameter": 6.6}, "face": "unknown",
            "source_refs": ["dimensions[12]"], "confidence": "medium"}  # fmt: skip
    assert check({"features": [hole]}, BLOCK).part.features[0].quantity == 4


def test_no_count_stays_1():
    """ "CHAMFER 1 x 45°" is a chamfer size, not a count."""
    chamfer = {"type": "CHAMFER_EDGE", "params": {"size": 1, "angle": 45}, "face": "unknown",
               "source_refs": ["notes[1]"], "confidence": "medium"}  # fmt: skip
    result = check({"features": [chamfer]}, BLOCK)
    assert result.part.features[0].quantity == 1
    assert not any("quantity" in n or "counts" in n for n in result.notes)


# ── 3. impossible geometry ───────────────────────────────────────────────────
def test_bush_v3_layout_is_caught():
    """v3: Ø51 (the bore, typed OD_CYLINDER) and Ø55 both length 76 from the left - two
    outside diameters over each other and over Ø64."""
    result = check(BUSH_V3_ANSWER, BUSH_V3)
    by_dia = {f.params.diameter: f for f in of_type(result, "OD_CYLINDER")}
    for d in (64.0, 51.0, 55.0):
        assert by_dia[d].confidence == "low"
    overlaps = [n for n in result.notes if "two outside diameters" in n]
    assert len(overlaps) == 3
    assert any("(Ø51, Ø55)" in n and "0-76 mm from the left end" in n for n in overlaps)
    assert all("impossible" in n for n in overlaps)


def test_bush_v2_layout_is_caught():
    """v2: Ø64 given length 76 over Ø60 (0-8), Ø51 and Ø55 both 62 from the right."""
    result = check(BUSH_V2_ANSWER, BUSH_V2)
    overlaps = [n for n in result.notes if "two outside diameters" in n]
    assert any("(Ø64, Ø60)" in n for n in overlaps)
    assert any("(Ø51, Ø55)" in n and "14-76 mm from the left end" in n for n in overlaps)
    assert all(f.confidence == "low" for f in of_type(result, "OD_CYLINDER"))


def test_a_consistent_turned_layout_is_not_flagged():
    fs = [
        turned("F1", "OD_CYLINDER", {"diameter": 64, "length": 8}),
        turned("F2", "OD_CYLINDER", {"diameter": 60, "length": 62}, at=8),
        turned("F3", "OD_CYLINDER", {"diameter": 55, "length": 6}, end="right"),
        turned("F4", "ID_BORE", {"diameter": 51, "depth": 76}),
        turned("F5", "GROOVE_OD", {"width": 2, "diameter": 56}, at=20),
    ]
    notes: list[str] = []
    out = enrich.check_geometry(fs, BUSH_BOX, notes)
    assert notes == [] and [f.confidence for f in out] == ["high"] * 5


def test_a_bore_not_smaller_than_its_od():
    fs = [
        turned("F1", "OD_CYLINDER", {"diameter": 60, "length": 76}),
        turned("F2", "ID_BORE", {"diameter": 60, "depth": 20}, end="right"),
    ]
    notes: list[str] = []
    out = enrich.check_geometry(fs, BUSH_BOX, notes)
    assert [f.confidence for f in out] == ["low", "low"]
    assert any("bore Ø60 is not smaller than the outside diameter Ø60" in n for n in notes)


def test_a_bore_as_large_as_the_part():
    notes: list[str] = []
    out = enrich.check_geometry([turned("F1", "ID_BORE", {"diameter": 64})], BUSH_BOX, notes)
    assert out[0].confidence == "low"
    assert any("not smaller than the part's diameter (64 mm)" in n for n in notes)


@pytest.mark.parametrize(
    "feature, text",
    [
        (turned("F1", "OD_CYLINDER", {"diameter": 60, "length": 80}), "length 80 mm is longer"),
        (turned("F1", "OD_CYLINDER", {"diameter": 60, "length": 8}, at=70), "runs past"),
        (turned("F1", "OD_CYLINDER", {"diameter": 70, "length": 8}), "diameter 70 mm is larger"),
    ],
)
def test_a_feature_longer_or_larger_than_the_part(feature, text):
    notes: list[str] = []
    out = enrich.check_geometry([feature], BUSH_BOX, notes)
    assert out[0].confidence == "low" and any(text in n for n in notes)


def test_a_prismatic_feature_larger_than_the_part():
    hole = Feature.model_validate(
        {"id": "F1", "type": "HOLE", "params": {"diameter": 6.6, "depth": 90},
         "source_refs": ["dimensions[0]"], "confidence": "high", "location": {"face": "top"}}
    )  # fmt: skip
    notes: list[str] = []
    box = BoundingBox(x=80, y=50, z=30, source_refs=["dimensions[0]"])
    out = enrich.check_geometry([hole], box, notes)
    assert out[0].confidence == "low" and any(
        "depth 90 mm is larger than the part" in n for n in notes
    )
    assert enrich.check_geometry([hole.model_copy(update={"params": hole.params.model_copy(
        update={"depth": 20})})], box, []) [0].confidence == "high"  # fmt: skip


def test_impossible_geometry_is_a_warning_not_a_gate_block():
    result = check(BUSH_V3_ANSWER, BUSH_V3)
    codes = {i.code for i in gate_issues(result.part, None)}
    assert all("GEOMETRY" not in c for c in codes)
    part = PartFeatures.model_validate(result.part.model_dump())  # stays a valid part model
    assert part.features


# ── 4. the view is required in Gemini's schema ───────────────────────────────
def test_view_fields_are_required_in_the_schema():
    feature = structuring.GeminiPartModel.model_json_schema()["$defs"]["GeminiFeature"]
    assert {"face_view", "face_view_edge"} <= set(feature["required"])
    for name in ("face_view", "face_view_edge"):  # required, but null is allowed
        assert {"type": "null"} in feature["properties"][name]["anyOf"]


def test_gemini_schema_keeps_them_required_and_nullable():
    from google.genai import _transformers

    class _Client:
        vertexai = False

    items = _transformers.t_schema(_Client(), structuring.GeminiPartModel).properties["features"]
    assert {"face_view", "face_view_edge"} <= set(items.items.required)
    assert items.items.properties["face_view"].nullable


def test_an_answer_stored_before_still_checks():
    """The run's mounting block answer has no face_view at all: still read, faces capped."""
    assert not any("face_view" in f for f in BLOCK_ANSWER["features"])
    result = check(BLOCK_ANSWER, BLOCK)
    assert result.rejected_features == [] and len(result.part.features) == 5
    assert all(f.confidence != "high" for f in result.part.features)
    assert sum("no view given" in n for n in result.notes) == 4


# ── 5. bounding box at the upper limit ───────────────────────────────────────
def test_locknut_box_is_at_the_upper_limits():
    box = check(LOCKNUT_ANSWER, LOCKNUT).part.bounding_box
    assert (box.x, box.y, box.z) == (217.424, 89.535, 89.535)  # 8.56", Ø3.525"
    assert {"tolerances[0]", "tolerances[2]"} <= set(box.source_refs)
    assert stock.turning_axis(box) == "x"


def test_the_box_note_names_the_dimension_and_tolerance():
    notes = check(LOCKNUT_ANSWER, LOCKNUT).notes
    assert ("Bounding box x: 216.916 -> 217.424 mm, the upper limit of dimensions[7] "
            "('8.54-8.56 [216.8-217.2]', tolerances[2])") in " ".join(notes)  # fmt: skip


def test_stock_must_hold_the_upper_limit():
    box = check(LOCKNUT_ANSWER, LOCKNUT).part.bounding_box
    nominal_bar = Stock.model_validate({"shape": "round_bar", "source": "user",
                                        "material_code": "GENERIC_STEEL",
                                        "dimensions": {"diameter": 89.52, "length": 220}})  # fmt: skip
    assert not stock.stock_fits(box, nominal_bar, round_part=True)  # holds Ø3.524", not Ø3.525"
    bigger = Stock.model_validate(
        nominal_bar.model_dump() | {"dimensions": {"diameter": 95.0, "length": 225.0}}
    )
    assert stock.stock_fits(box, bigger, round_part=True)


@pytest.mark.parametrize(
    "verified, dim, side, expected",
    [
        (BUSH_V3, 6, 51.0, 51.1),  # Ø51 +0.1 (plus_minus): nominal + plus deviation
        (BUSH_V3, 7, 55.0, 55.0),  # Ø55 -0.1: no plus deviation
        (BUSH_V2, 6, 51.0, 51.1),  # Ø51 ±0.1
        (BUSH_V2, 1, 60.0, 60.0),  # "0 / -0.030" typed limits: deviations, no plus
        (BUSH_V3, 0, 64.0, 64.0),  # no tolerance
    ],
)
def test_box_side_upper_limit_rule(verified, dim, side, expected):
    answer = {"bounding_box": {"x": side, "y": side, "z": 76.0,
                               "source_refs": [f"dimensions[{dim}]", "dimensions[2]"]},
              "features": []}  # fmt: skip
    box = check(answer, verified).part.bounding_box
    assert (box.x, box.y, box.z) == (expected, expected, 76.0)


def test_the_tolerance_of_a_box_side_becomes_a_box_ref():
    """Gemini cited only the dimension; its tolerance (dimension_ref) is added to the box's
    source_refs, so the 51.1 is traceable and the tolerance counts as used."""
    answer = {"bounding_box": {"x": 51.0, "y": 51.0, "z": 76.0,
                               "source_refs": ["dimensions[6]", "dimensions[2]"]},
              "features": []}  # fmt: skip
    part = check(answer, BUSH_V3).part
    assert part.bounding_box.source_refs == ["dimensions[6]", "dimensions[2]", "tolerances[3]"]
    assert "tolerances[3]" not in part.unassigned_facts


def test_a_box_already_at_the_upper_limit_is_unchanged():
    answer = copy.deepcopy(LOCKNUT_ANSWER)
    answer["bounding_box"] |= {"x": 217.424, "y": 89.535, "z": 89.535}
    result = check(answer, LOCKNUT)
    assert (result.part.bounding_box.x, result.part.bounding_box.y) == (217.424, 89.535)
    assert not any(n.startswith("Bounding box x") for n in result.notes)


# ── 6. N grades ──────────────────────────────────────────────────────────────
ISO_1302 = {1: 0.025, 2: 0.05, 3: 0.1, 4: 0.2, 5: 0.4, 6: 0.8, 7: 1.6, 8: 3.2, 9: 6.3,
            10: 12.5, 11: 25.0, 12: 50.0}  # fmt: skip


@pytest.mark.parametrize("grade, ra", ISO_1302.items())
def test_n_grades_use_the_iso_1302_table(grade, ra):
    fact = {"surface_finish": [{"id": "s1", "raw_text": f"N{grade}", "parameter": "N_grade",
                                "value": float(grade), "unit": "um"}]}  # fmt: skip
    s = facts.in_mm(fact)["surface_finish"][0]
    assert (s["parameter"], s["value"], s["unit"], s["raw_text"]) == ("Ra", ra, "um", f"N{grade}")


@pytest.mark.parametrize(
    "fact, expected",
    [
        ({"raw_text": "N 7", "parameter": "other"}, 1.6),  # the text decides
        ({"raw_text": "", "parameter": "N_grade", "value": 9}, 6.3),  # the parameter decides
        ({"raw_text": "N13", "parameter": "N_grade", "value": 13}, 13),  # not a grade: as is
        ({"raw_text": "Ra 3.2", "parameter": "Ra", "value": 3.2}, 3.2),
    ],
)
def test_what_is_an_n_grade(fact, expected):
    assert facts.in_mm({"surface_finish": [fact]})["surface_finish"][0]["value"] == expected


def test_bush_n8_is_ra_3_2_with_its_text():
    result = check(BUSH_V3_ANSWER, BUSH_V3)
    finishes = [s for f in result.part.features for s in f.surface_finishes]
    assert finishes and all(
        (s.parameter, s.value, s.unit, s.text, s.text_unit) == ("Ra", 3.2, "um", "N8", None)
        for s in finishes
    )


def test_bush_ra_8_from_n8_is_not_kept():
    """Lite wrote ra 8 (the grade number) on Ø51 and Ø55: N8 is Ra 3.2, so 8 is not a number
    of the finish fact - cleared (8 is the 8 mm length elsewhere), never stored as 8 µm."""
    result = check(BUSH_V3_ANSWER, BUSH_V3)
    assert all(f.params.ra != 8 for f in result.part.features)
    assert sum("param ra cleared" in n for n in result.notes) == 2


def test_gemini_is_shown_the_ra_value():
    listing = structuring.build_contents([], BUSH_V3)[-2]
    line = next(x for x in listing.splitlines() if x.startswith("surface_finish[0]"))
    assert '"value": 3.2' in line and '"raw_text": "N8"' in line and "N_grade" in line


# ── prompt ───────────────────────────────────────────────────────────────────
def test_prompt_has_the_one_callout_rule():
    prompt = structuring.load_system_prompt()
    assert "One callout -> one feature" in prompt
    assert "Never copy a value, a thread size\n   or a count" in prompt
    assert "answer it for EVERY feature" in prompt
    assert structuring.PROMPT_VERSION == "part-model-structure-v5"
