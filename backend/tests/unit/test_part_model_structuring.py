"""
Module 2.5, Step 4: feature structuring. Gemini is replaced by a stand-in that returns a fixed
answer; everything else (fact refs, traceability checks, material, unassigned facts) is real.
"""

import copy
import importlib.util
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.part_model import FEATURE_TYPES, Feature, PartFeatures
from app.services.extraction.errors import ModelError
from app.services.part_model import facts, structuring
from app.services.part_model.gate import gate_issues
from app.services.part_model.material import normalise_alias, resolve_material
from app.services.part_model.structuring import (
    PROMPT_VERSION,
    GeminiPartModel,
    build_contents,
    check_output,
    load_system_prompt,
    structure_features,
)

# The spec's example part: an aluminium block with a reamed hole and two tapped holes.
VERIFIED = {
    "metadata": [{"key": "part_name", "raw_text": "Bracket", "source": "title_block"}],
    "material": [
        {
            "id": "m1",
            "item_kind": "base_material",
            "family": "aluminium",
            "grade": "6061",
            "condition": "T6",
            "raw_text": "AlMgSi1 6061-T6",
            "source": "title_block",
        },
    ],
    "notes": [
        {"id": "n1", "note_type": "manufacturing", "raw_text": "Break all edges 0,5 x 45°"},
        {"id": "n2", "note_type": "marking", "raw_text": "Mark part no."},
        {"id": "n3", "note_type": "general", "raw_text": "Unspecified tolerances ISO 2768-m"},
    ],
    "features": [
        {"id": "f1", "feature_type": "hole", "count": 1, "raw_text": "Ø10 H7"},
        {"id": "f2", "feature_type": "threaded_hole", "count": 2, "raw_text": "2x M8x1.25"},
    ],
    "dimensions": [
        {
            "id": "d1",
            "dim_type": "diameter",
            "value": 10,
            "unit": "mm",
            "feature_ref": "f1",
            "raw_text": "Ø10 H7",
        },
        {
            "id": "d2",
            "dim_type": "depth",
            "value": 25,
            "unit": "mm",
            "feature_ref": "f1",
            "raw_text": "25",
        },
        {"id": "d3", "dim_type": "length", "value": 60, "unit": "mm", "raw_text": "60"},
        {"id": "d4", "dim_type": "length", "value": 40, "unit": "mm", "raw_text": "40"},
        {"id": "d5", "dim_type": "length", "value": 20, "unit": "mm", "raw_text": "20"},
        {
            "id": "d6",
            "dim_type": "location",
            "value": 20,
            "unit": "mm",
            "feature_ref": "f1",
            "raw_text": "20",
        },
    ],
    "tolerances": [
        {"id": "t1", "tol_type": "fit", "fit_code": "H7", "dimension_ref": "d1", "raw_text": "H7"},
    ],
    "gdt": [],
    "threads": [
        {
            "id": "th1",
            "standard": "ISO",
            "kind": "internal",
            "nominal_diameter": 8,
            "pitch": 1.25,
            "depth": 15,
            "feature_ref": "f2",
            "raw_text": "2x M8x1.25 ↧15",
        },
    ],
    "surface_finish": [
        {
            "id": "s1",
            "parameter": "Ra",
            "value": 1.6,
            "unit": "um",
            "feature_ref": "f1",
            "raw_text": "Ra 1.6",
        },
    ],
    "unclassified": [],
    "p1_check": {"dimensions": "found"},
}
ALIASES = {"6061": "AL_6061_T6", "AL6061": "AL_6061_T6", "EN8": "EN8_C40", "C45": "C45_QT"}

HOLE = {
    "type": "HOLE",
    "params": {"diameter": 10, "depth": 25, "through": False, "it_grade": 7, "ra": 1.6},
    "face": "top",
    "face_view": "TOP VIEW",
    "location_note": "20 mm from left edge",
    "source_refs": [
        "features[0]",
        "dimensions[0]",
        "dimensions[1]",
        "dimensions[5]",
        "tolerances[0]",
        "surface_finish[0]",
    ],
    "confidence": "high",
}
TAPPED = {
    "type": "THREADED_HOLE",
    "params": {"thread_designation": "M8x1.25", "depth": 15},
    "face": "unknown",
    "source_refs": ["features[1]", "threads[0]"],
    "confidence": "medium",
}
CHAMFER = {
    "type": "CHAMFER_EDGE",
    "params": {"size": 0.5, "angle": 45},
    "face": "unknown",
    "source_refs": ["notes[0]"],
    "confidence": "medium",
}
BBOX = {
    "x": 60,
    "y": 40,
    "z": 20,
    "source_refs": ["dimensions[2]", "dimensions[3]", "dimensions[4]"],
}
GOOD = {"bounding_box": BBOX, "features": [HOLE, TAPPED, CHAMFER]}


def check(output, verified=VERIFIED, aliases=ALIASES):
    return check_output(copy.deepcopy(output), verified, aliases)


def with_feature(index, **changes):
    out = copy.deepcopy(GOOD)
    out["features"][index] = out["features"][index] | changes
    return out


def assert_nothing_dropped(part: PartFeatures, verified=VERIFIED):
    """Acceptance criterion: every verified fact is used or listed as unassigned, once."""
    used = part.used_refs()
    assert used.isdisjoint(part.unassigned_facts)
    assert used | set(part.unassigned_facts) == set(facts.all_refs(verified))


def assert_every_value_traceable(part: PartFeatures, original=VERIFIED):
    """Acceptance criterion: no feature value that is not in the facts it references
    (numbers compared in mm; a thread designation as written)."""
    verified = facts.in_mm(original)
    for f in part.features:
        allowed = facts.numbers_of(verified, f.source_refs)
        values = {
            facts.number_key(v)
            for v in f.params.model_dump(exclude_none=True).values()
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        }
        values |= facts.numbers_in_text(f.location.note)
        for t in f.tolerances:  # tolerance numbers are mm values of the referenced fact
            values |= {facts.number_key(v) for v in (t.upper_mm, t.lower_mm) if v is not None}
        for fin in f.surface_finishes:
            values |= {facts.number_key(fin.value)} if fin.value is not None else set()
        assert values <= allowed, (f.id, values - allowed)
        as_written = allowed | facts.numbers_of(original, f.source_refs)
        for text in (f.params.thread_designation, f.params.thread_class):
            assert facts.numbers_in_text(text) <= as_written


# ── the good case ───────────────────────────────────────────────────────────
def test_good_output_becomes_the_part_model():
    result = check(GOOD)
    part = result.part
    assert result.rejected_features == [] and result.notes == []
    assert [(f.id, f.type) for f in part.features] == [
        ("F1", "HOLE"),
        ("F2", "THREADED_HOLE"),
        ("F3", "CHAMFER_EDGE"),
    ]
    hole = part.features[0]
    assert hole.params.model_dump(exclude_none=True) == {
        "diameter": 10,
        "depth": 25,
        "through": False,
        "it_grade": 7,
        "ra": 1.6,
    }
    assert [t.model_dump() for t in hole.tolerances] == [
        {
            "source_ref": "tolerances[0]",
            "tol_type": "fit",
            "fit_code": "H7",
            "upper_mm": None,
            "lower_mm": None,
            "text": "H7",
            "nominal_mm": 10.0,  # the dimension the fit is linked to
            "text_unit": None,  # a fit code has no unit
        }
    ]
    assert [f.model_dump() for f in hole.surface_finishes] == [
        {
            "source_ref": "surface_finish[0]",
            "parameter": "Ra",
            "value": 1.6,
            "unit": "um",
            "text": "Ra 1.6",
            "text_unit": "um",
        }
    ]
    assert (hole.location.face, hole.location.note) == ("top", "20 mm from left edge")
    assert hole.origin == "generated" and hole.confidence == "high"
    assert part.bounding_box.model_dump() == {**BBOX, "unit": "mm", "turning_axis": None}
    assert part.material.model_dump() == {
        "material_code": "AL_6061_T6",
        "raw_text": "AlMgSi1 6061-T6",
        "source_refs": ["material[0]"],
        "candidates": [],
        "heat_treatment": None,
    }
    assert part.unassigned_facts == ["metadata[0]", "notes[1]", "notes[2]"]
    assert_nothing_dropped(part)
    assert_every_value_traceable(part)


def test_stored_result_is_a_valid_part_model():
    part = check(GOOD).part
    assert PartFeatures.model_validate(part.model_dump(mode="json")) == part


def test_gemini_unassigned_list_is_ignored_and_recomputed():
    result = check(GOOD | {"unassigned_facts": ["dimensions[0]"]})
    assert result.part.unassigned_facts == ["metadata[0]", "notes[1]", "notes[2]"]


# ── bad refs: dropped, the feature kept while one valid ref is left ─────────
@pytest.mark.parametrize("bad", ["dimensions[9]", "dimension[0]", "p1_check[0]", "gdt[0]"])
def test_a_ref_that_does_not_exist_is_dropped_and_the_feature_kept(bad):
    result = check(with_feature(1, source_refs=["features[1]", "threads[0]", bad]))
    assert result.rejected_features == []
    tapped = next(f for f in result.part.features if f.type == "THREADED_HOLE")
    assert bad not in tapped.source_refs
    assert {"features[1]", "threads[0]"} <= set(tapped.source_refs)
    assert tapped.confidence == "low"
    assert any(
        n.startswith(f"{tapped.id} (THREADED_HOLE): source_ref {bad!r} cleared")
        and "does not exist in the verified data" in n
        for n in result.notes
    )
    assert_nothing_dropped(result.part)


def test_a_ref_listed_twice_is_kept_once_without_lowering_confidence():
    result = check(with_feature(1, source_refs=["features[1]", "threads[0]", "threads[0]"]))
    assert result.rejected_features == []
    tapped = next(f for f in result.part.features if f.type == "THREADED_HOLE")
    assert tapped.source_refs.count("threads[0]") == 1
    assert tapped.confidence == TAPPED["confidence"]
    note = f"{tapped.id} (THREADED_HOLE): source refs listed twice, kept once: threads[0]."
    assert note in result.notes


@pytest.mark.parametrize(
    "refs, reasons",
    [
        ([], ["it has no source_refs"]),
        (["dimensions[9]"], ["source_ref 'dimensions[9]' does not exist in the verified data"]),
    ],
)
def test_no_valid_ref_left_rejects_the_feature(refs, reasons):
    result = check(with_feature(1, source_refs=refs))
    assert [r.feature["type"] for r in result.rejected_features] == ["THREADED_HOLE"]
    assert result.rejected_features[0].reasons == reasons
    assert [f.id for f in result.part.features] == ["F1", "F2"]  # renumbered
    assert [f.type for f in result.part.features] == ["HOLE", "CHAMFER_EDGE"]
    assert_nothing_dropped(result.part)


def test_facts_of_a_rejected_feature_become_unassigned():
    result = check(with_feature(1, type="NOT_A_TYPE", source_refs=["features[1]", "threads[0]"]))
    assert [r.feature["type"] for r in result.rejected_features] == ["NOT_A_TYPE"]
    assert {"features[1]", "threads[0]"} <= set(result.part.unassigned_facts)


@pytest.mark.parametrize("param, value", [("depth", 30), ("it_grade", 9)])
def test_an_invented_value_clears_the_param_and_keeps_the_feature(param, value):
    """A number that no verified fact states is invented: that param is cleared (a depth is
    then filled again from the depth fact the hole cites - see enrich.fill_depth)."""
    result = check(with_feature(0, params={**HOLE["params"], param: value}))
    assert result.rejected_features == []
    hole = next(f for f in result.part.features if f.type == "HOLE")
    assert hole.confidence == "low" and getattr(hole.params, param) != value
    assert any(
        n.startswith(f"{hole.id} (HOLE): param {param} cleared")
        and f"{value} is not in any verified fact (not on the drawing)" in n
        for n in result.notes
    )
    assert_every_value_traceable(result.part)


def test_a_number_of_a_fact_it_does_not_cite_clears_the_param():
    """25 is a verified number, but not in a fact this feature cites: Gemini took it from the
    wrong fact. The feature is kept, that param cleared, confidence low, the note names the
    fact that has it."""
    result = check(
        with_feature(0, source_refs=[r for r in HOLE["source_refs"] if r != "dimensions[1]"])
    )
    assert result.rejected_features == []
    hole = next(f for f in result.part.features if f.type == "HOLE")
    assert hole.confidence == "low"
    note = next(n for n in result.notes if n.startswith(f"{hole.id} (HOLE): param depth cleared"))
    assert "25 is not in the facts it cites but in dimensions[1]" in note
    assert "(it was: 25). Check it." in note  # depth is optional on a HOLE
    # dimensions[1] is linked to the hole's Module 1 feature in the verified data: attached,
    # and the depth is filled again from it - now traced to a fact the feature cites
    assert "dimensions[1]" in hole.source_refs and hole.params.depth == 25
    assert any(n.startswith(f"{hole.id} (HOLE): depth 25 filled from dimensions[1]")
               for n in result.notes)  # fmt: skip
    assert_every_value_traceable(result.part)


def test_an_invented_thread_size_is_cleared():
    result = check(with_feature(1, params={"thread_designation": "M10x1.5", "depth": 15}))
    assert result.rejected_features == []
    tapped = next(f for f in result.part.features if f.type == "THREADED_HOLE")
    assert tapped.params.thread_designation is None and tapped.confidence == "low"
    assert any(
        "param thread_designation cleared" in n
        and "1.5, 10 is not in any verified fact" in n
        and n.endswith("Enter the thread_designation.")
        for n in result.notes
    )


def test_all_problems_of_a_feature_are_listed():
    result = check(
        with_feature(
            0,
            params={**HOLE["params"], "depth": 30, "it_grade": 9},
            location_note="35 mm from left edge",
        )
    )
    assert result.rejected_features == []
    cleared = [n.split(" cleared")[0] for n in result.notes if " cleared and confidence" in n]
    assert cleared == ["F1 (HOLE): param depth", "F1 (HOLE): param it_grade",
                       "F1 (HOLE): location note"]  # fmt: skip


# ── location notes: free text, never a reason to reject ─────────────────────
def test_an_untraceable_location_note_is_cleared_not_rejected():
    result = check(with_feature(0, location_note="35 mm from left edge", confidence="high"))
    assert result.rejected_features == []
    hole = result.part.features[0]
    assert (hole.type, hole.location.note, hole.confidence) == ("HOLE", "", "low")
    assert hole.params.depth == 25  # the rest of the feature is kept as it was
    assert [n for n in result.notes if n.startswith("F1 ")] == [
        (
            "F1 (HOLE): location note cleared and confidence set to low - location note: 35 "
            "not in its source facts (it was: '35 mm from left edge'). Check where the "
            "feature is."
        )
    ]
    assert_every_value_traceable(result.part)


def test_a_traceable_location_note_is_kept_with_its_confidence():
    result = check(with_feature(0, location_note="20 mm from left edge", confidence="high"))
    hole = result.part.features[0]
    assert (hole.location.note, hole.confidence) == ("20 mm from left edge", "high")
    assert not [n for n in result.notes if "location note" in n]


def test_tolerance_and_finish_text_from_gemini_is_ignored():
    """They are built from the referenced facts, never from Gemini's text."""
    result = check(with_feature(0, tolerance="H8", surface_finish="Ra 0.8"))
    hole = result.part.features[0]
    assert [t.fit_code for t in hole.tolerances] == ["H7"]
    assert [f.value for f in hole.surface_finishes] == [1.6]


def test_a_feature_without_tolerance_facts_has_no_tolerances():
    tapped = check(GOOD).part.features[1]
    assert tapped.tolerances == [] and tapped.surface_finishes == []


@pytest.mark.parametrize(
    "bad",
    [{"type": "fillet"}, {"face": "side"}, {"confidence": "sure"}, {"params": "Ø10"}],
)
def test_features_outside_the_schema_are_rejected_and_the_rest_kept(bad):
    result = check(with_feature(2, **bad))
    assert len(result.rejected_features) == 1
    assert result.rejected_features[0].feature["source_refs"] == ["notes[0]"]
    assert [f.type for f in result.part.features] == ["HOLE", "THREADED_HOLE"]
    assert "notes[0]" in result.part.unassigned_facts


def test_a_feature_that_is_not_an_object_is_rejected():
    result = check(GOOD | {"features": [HOLE, "a hole"]})
    assert result.rejected_features[0].feature == {"value": "a hole"}
    assert len(result.part.features) == 1


def test_a_value_valid_for_gemini_but_not_for_the_part_model_is_cleared():
    """The Feature model refuses an angle of 200°: that param is cleared, validated again."""
    verified = copy.deepcopy(VERIFIED)
    verified["notes"][0]["raw_text"] = "Break all edges 0,5 x 200°"
    result = check(with_feature(2, params={"size": 0.5, "angle": 200}), verified=verified)
    assert result.rejected_features == []
    chamfer = next(f for f in result.part.features if f.type == "CHAMFER_EDGE")
    assert (chamfer.params.size, chamfer.params.angle, chamfer.confidence) == (0.5, None, "low")
    assert any(
        n.startswith(f"{chamfer.id} (CHAMFER_EDGE): param angle cleared") and "(it was: 200)" in n
        for n in result.notes
    )


def test_an_error_at_a_field_that_cannot_be_cleared_is_not_cleared():
    g = structuring.GeminiFeature.model_validate(
        dict.fromkeys(structuring._REQUIRED_NULLABLE) | HOLE
    )
    with pytest.raises(ValidationError) as exc:
        Feature.model_validate({"id": "F1", "type": "NOT_A_TYPE", "location": {"face": "top"},
                                "confidence": "high"})  # fmt: skip
    assert structuring._clearable(g, exc.value) is None


# ── bounding box ────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "bbox, note",
    [
        (None, "overall size of the part was not found"),
        (BBOX | {"x": 65}, "bounding_box: 65 not in its source facts"),
        (
            BBOX | {"source_refs": ["dimensions[2]", "dimensions[99]"]},
            "source_ref 'dimensions[99]' does not exist",
        ),
        (BBOX | {"source_refs": []}, "it has no source_refs"),
        (BBOX | {"z": 0, "source_refs": BBOX["source_refs"]}, "bounding_box: 0 not in"),
        ({"x": 60}, "Field required"),
    ],
)
def test_bounding_box_problems_leave_it_out_with_a_note(bbox, note):
    result = check(GOOD | {"bounding_box": bbox})
    assert result.part.bounding_box is None
    assert any(note in n for n in result.notes), result.notes
    assert {"dimensions[2]", "dimensions[3]", "dimensions[4]"} <= set(result.part.unassigned_facts)
    assert_nothing_dropped(result.part)


# ── material ────────────────────────────────────────────────────────────────
def test_unmatched_material_is_left_for_the_user():
    verified = copy.deepcopy(VERIFIED)
    verified["material"][0].update(grade="C45E", condition="as supplied", raw_text="STEEL")
    result = check(GOOD, verified=verified)
    assert result.part.material.material_code is None
    assert result.part.material.raw_text == "STEEL"
    assert result.part.material.source_refs == ["material[0]"]
    assert result.notes == [
        "Material not matched to the tooling materials list (STEEL); choose it before confirming."
    ]


@pytest.mark.parametrize(
    "items, code",
    [
        ([{"item_kind": "base_material", "grade": "6061", "condition": "T6"}], "AL_6061_T6"),
        ([{"item_kind": "base_material", "grade": "AL-6061"}], "AL_6061_T6"),
        ([{"item_kind": "base_material", "raw_text": "EN 8"}], "EN8_C40"),
        (
            [{"item_kind": "base_material", "grade": "C45", "raw_text": "EN8"}],
            None,
        ),  # grade and text disagree: both offered, none picked (fix 4)
        ([{"item_kind": "base_material", "grade": "C45E"}], None),  # no guessing
        (
            [
                {"item_kind": "base_material", "grade": "6061"},
                {"item_kind": "base_material", "grade": "EN8"},
            ],
            None,
        ),  # conflicting
        (
            [
                {"item_kind": "base_material", "grade": "6061"},
                {"item_kind": "base_material", "grade": "unknown alloy"},
            ],
            None,
        ),
        (
            [
                {"item_kind": "base_material", "grade": "6061"},
                {"item_kind": "base_material", "raw_text": "AL 6061"},
            ],
            "AL_6061_T6",
        ),  # agree
        ([{"item_kind": "heat_treatment", "raw_text": "EN8"}], None),  # not a base material
        ([], None),
    ],
)
def test_resolve_material(items, code):
    material = resolve_material({"material": items}, ALIASES)
    assert material.material_code == code
    assert material.source_refs == [f"material[{i}]" for i in range(len(items))]


def test_alias_normalisation_matches_the_tooling_script():
    path = Path(__file__).resolve().parents[3] / "tools" / "tooling_db" / "resolve_feature.py"
    spec = importlib.util.spec_from_file_location("resolve_feature", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for text in ["EN 8", "AL-6061 (T6)", "is 2062/e250", "1.0503", "S275_JR", "  ss 304l "]:
        assert normalise_alias(text) == module.norm(text)


# ── facts ───────────────────────────────────────────────────────────────────
def test_all_refs_in_schema_order():
    assert facts.all_refs(VERIFIED) == [
        "metadata[0]",
        "material[0]",
        "notes[0]",
        "notes[1]",
        "notes[2]",
        "features[0]",
        "features[1]",
        "dimensions[0]",
        "dimensions[1]",
        "dimensions[2]",
        "dimensions[3]",
        "dimensions[4]",
        "dimensions[5]",
        "tolerances[0]",
        "threads[0]",
        "surface_finish[0]",
    ]


def test_numbers_of_a_fact():
    assert facts.numbers_in(VERIFIED["notes"][0]) == {0.5, 45}  # "0,5" is a decimal comma
    assert facts.numbers_in(VERIFIED["threads"][0]) == {2, 8, 1.25, 15}
    assert facts.numbers_in({"id": "d3", "value": -0.1, "flag": True}) == {0.1}  # id, bool skipped
    assert facts.numbers_in({"raw_text": "Ø55-0.1"}) == {55, 0.1}


def test_fact_listing_for_the_prompt_uses_refs_for_links():
    text = facts.describe_facts(VERIFIED)
    line = next(x for x in text.splitlines() if x.startswith("dimensions[0]: "))
    assert json.loads(line.split(": ", 1)[1]) == {
        "dim_type": "diameter",
        "value": 10,
        "unit": "mm",
        "feature_ref": "features[0]",
        "raw_text": "Ø10 H7",
    }
    assert '"dimension_ref": "dimensions[0]"' in text
    assert '"id"' not in text and "title_block" not in text
    assert facts.describe_facts({}) == "(no verified facts)"


# ── inch drawings ───────────────────────────────────────────────────────────
INCH = {
    "dimensions": [
        {
            "id": "d1",
            "dim_type": "diameter",
            "value": 3.524,
            "unit": "inch",
            "raw_text": "3.524-3.525",
        },
        {
            "id": "d2",
            "dim_type": "length",
            "value": 1.5,
            "unit": "inch",
            "raw_text": "1.500 [38.1]",
        },
        {
            "id": "d4",
            "dim_type": "chamfer",
            "value": 0.03,
            "secondary_value": 45,
            "unit": "inch",
            "raw_text": ".03 x 45°",
        },
        {"id": "d3", "dim_type": "angle", "value": 45, "unit": "deg", "raw_text": "45°"},
    ],
    "tolerances": [
        {
            "id": "t1",
            "tol_type": "plus_minus",
            "upper": 0.001,
            "lower": 0,
            "dimension_ref": "d1",
            "raw_text": "+.001/-0",
        },
    ],
    "threads": [
        {
            "id": "th1",
            "standard": "UNC",
            "tpi": 16,
            "depth": 0.75,
            "raw_text": "3/8-16 UNC-2B .75 DEEP",
        }
    ],
    "gdt": [{"id": "g1", "kind": "frame", "value": 0.002, "raw_text": "⌖ .002 A"}],
    "surface_finish": [
        {"id": "s1", "parameter": "Ra", "value": 63, "unit": "uin", "raw_text": "63"}
    ],
}


def test_inch_facts_are_converted_to_mm():
    mm = facts.in_mm(INCH)
    assert facts.is_inch_drawing(INCH)
    d1, d2, chamfer, angle = mm["dimensions"]
    assert (d1["value"], d1["unit"], d1["converted_from"]) == (89.5096, "mm", "inch")
    assert d2["value"] == 38.1
    assert (chamfer["value"], chamfer["secondary_value"]) == (0.762, 45)  # angle: degrees
    assert d2["raw_text"] == "1.500 [38.1]"  # as written
    assert angle == INCH["dimensions"][3]  # degrees untouched
    assert (mm["tolerances"][0]["upper"], mm["tolerances"][0]["lower"]) == (0.0254, 0)
    assert mm["threads"][0]["depth"] == 19.05 and mm["threads"][0]["tpi"] == 16
    assert mm["gdt"][0]["value"] == 0.0508
    assert (mm["surface_finish"][0]["value"], mm["surface_finish"][0]["unit"]) == (1.6, "um")
    assert INCH["dimensions"][0]["value"] == 3.524  # input not changed
    assert facts.all_refs(mm) == facts.all_refs(INCH)


def test_mm_drawing_is_left_as_it_is():
    assert not facts.is_inch_drawing(VERIFIED)
    assert facts.in_mm(VERIFIED) == VERIFIED


def test_tolerance_follows_the_unit_of_its_dimension():
    mixed = {
        "dimensions": [
            {"id": "d1", "value": 10, "unit": "mm"},
            {"id": "d2", "value": 10, "unit": "mm"},
            {"id": "d3", "value": 1, "unit": "inch"},
        ],
        "tolerances": [
            {"id": "t1", "upper": 0.1, "dimension_ref": "d1"},
            {"id": "t2", "upper": 0.001, "dimension_ref": "d3"},
            {"id": "t3", "upper": 0.2},
        ],
    }  # no dimension: drawing unit (mm)
    t1, t2, t3 = facts.in_mm(mixed)["tolerances"]
    assert (t1["upper"], t2["upper"], t3["upper"]) == (0.1, 0.0254, 0.2)


def test_inch_drawing_features_must_use_mm_values():
    bore = {
        "type": "OD_CYLINDER",
        "params": {"diameter": 89.5096},
        "face": "unknown",
        "source_refs": ["dimensions[0]", "tolerances[0]"],
        "confidence": "high",
    }
    result = check({"bounding_box": None, "features": [bore]}, verified=INCH)
    assert [f.params.diameter for f in result.part.features] == [89.5096]
    assert any(n.startswith("Inch drawing:") for n in result.notes)

    inches = bore | {"params": {"diameter": 3.524}}  # the inch value, from raw_text
    result = check({"bounding_box": None, "features": [inches]}, verified=INCH)
    # the inch number is only in the raw text, which is not a number of the facts in mm
    assert result.rejected_features == []
    od = result.part.features[0]
    assert od.params.diameter is None and od.confidence == "low"
    assert any(
        "param diameter cleared" in n
        and "3.524 is a number as written (in inch) in dimensions[0]" in n
        and "params are in mm" in n
        for n in result.notes
    )


def test_inch_tolerance_numbers_are_mm_and_the_text_is_labelled_inch():
    """Part A 1: no number with an unclear unit."""
    bore = {
        "type": "OD_CYLINDER",
        "params": {"diameter": 89.5096, "ra": 1.6},
        "face": "unknown",
        "source_refs": ["dimensions[0]", "tolerances[0]", "surface_finish[0]"],
        "confidence": "high",
    }
    result = check({"bounding_box": None, "features": [bore]}, verified=INCH)
    assert result.rejected_features == []
    f = result.part.features[0]
    assert [t.model_dump() for t in f.tolerances] == [
        {
            "source_ref": "tolerances[0]",
            "tol_type": "plus_minus",
            "fit_code": None,
            "upper_mm": 0.0254,
            "lower_mm": 0,
            "text": "+.001/-0",
            "nominal_mm": 89.5096,  # 3.524" in mm
            "text_unit": "inch",
        }
    ]
    assert [fin.model_dump() for fin in f.surface_finishes] == [
        {
            "source_ref": "surface_finish[0]",
            "parameter": "Ra",
            "value": 1.6,
            "unit": "um",
            "text": "63",
            "text_unit": "uin",
        }
    ]
    assert f.params.ra == 1.6


def test_inch_limit_tolerance_on_the_locknut_bore():
    """The case from the review: a Ø3.524-3.525 bore must not end up with inch limits."""
    verified = {
        "dimensions": [
            {
                "id": "d1",
                "dim_type": "diameter",
                "value": 3.524,
                "unit": "inch",
                "raw_text": "Ø3.524-3.525",
            }
        ],
        "tolerances": [
            {
                "id": "t1",
                "tol_type": "limits",
                "upper": 3.525,
                "lower": 3.524,
                "dimension_ref": "d1",
                "raw_text": "3.524-3.525",
            }
        ],
    }
    bore = {
        "type": "ID_BORE",
        "params": {"diameter": 89.5096},
        "face": "unknown",
        "source_refs": ["dimensions[0]", "tolerances[0]"],
        "confidence": "high",
    }
    f = check({"bounding_box": None, "features": [bore]}, verified=verified).part.features[0]
    t = f.tolerances[0]
    assert (t.upper_mm, t.lower_mm, t.text, t.text_unit) == (89.535, 89.5096, "3.524-3.525", "inch")


def test_inch_location_note_must_use_mm():
    """The drawing's inch text in a note is not a number of the facts (they are in mm)."""
    note = {
        "type": "CHAMFER_EDGE",
        "params": {"size": 0.762, "angle": 45},
        "face": "unknown",
        "source_refs": ["dimensions[2]", "dimensions[1]"],
        "confidence": "high",
    }
    ok = check({"features": [note | {"location_note": "38.1 from left end"}]}, verified=INCH)
    assert ok.rejected_features == []
    assert ok.part.features[0].location.note == "38.1 from left end"
    # as Gemini wrote it in the flash run: inch value + bracketed mm
    inch = check(
        {"features": [note | {"location_note": "1.5 [38.1] from left end"}]}, verified=INCH
    )
    assert inch.rejected_features == []
    chamfer = inch.part.features[0]
    assert (chamfer.location.note, chamfer.confidence) == ("", "low")
    assert any(
        n.startswith("F1 (CHAMFER_EDGE): location note cleared") and "1.5 not in its" in n
        for n in inch.notes
    )


@pytest.mark.parametrize("uin, um", [(63, 1.6), (125, 3.2), (32, 0.8), (250, 6.3), (100, 2.54)])
def test_roughness_uses_the_standard_series(uin, um):
    mm = facts.in_mm({"surface_finish": [{"parameter": "Ra", "value": uin, "unit": "uin"}]})
    assert mm["surface_finish"][0]["value"] == um


def test_inch_chamfer_angle_is_traceable():
    chamfer = {
        "type": "CHAMFER_EDGE",
        "params": {"size": 0.762, "angle": 45},
        "face": "unknown",
        "source_refs": ["dimensions[2]"],
        "confidence": "high",
    }
    result = check({"bounding_box": None, "features": [chamfer]}, verified=INCH)
    assert result.rejected_features == []


def test_prompt_facts_are_in_mm():
    listing = build_contents([], INCH)[1]
    line = next(x for x in listing.splitlines() if x.startswith("dimensions[0]: "))
    assert json.loads(line.split(": ", 1)[1])["value"] == 89.5096


# ── the Gemini call ─────────────────────────────────────────────────────────
class FakeResponse:
    def __init__(self, text):
        self.text = text
        self.candidates = []


def fake_gemini(text, calls):
    async def generate(contents, **kwargs):
        calls.append((contents, kwargs))
        return FakeResponse(text), "gemini-test-model"

    return generate


async def test_structure_features_sends_file_facts_and_instructions():
    calls = []
    file_part = object()
    result = await structure_features(
        VERIFIED, [file_part], ALIASES, generate=fake_gemini(json.dumps(GOOD), calls)
    )
    contents, kwargs = calls[0]
    assert contents[0] is file_part
    assert contents[1].startswith("PROJECTION: ")
    assert contents[2].startswith("VERIFIED FACTS:\n") and "dimensions[5]" in contents[2]
    assert "Group the VERIFIED FACTS" in contents[3]
    assert kwargs["schema"] is GeminiPartModel
    assert kwargs["purpose"] == "part_model"
    assert kwargs["system_prompt"] == load_system_prompt()
    assert result.model == "gemini-test-model"
    assert result.prompt_version == PROMPT_VERSION
    assert result.generated_by == "gemini"
    assert len(result.part.features) == 3


async def test_gemini_answer_is_kept_exactly_as_returned():
    """Part A 1: the raw text, before any check - rejected features included."""
    output = with_feature(0, type="NOT_A_TYPE")  # rejected
    text = json.dumps(output, indent=1) + "\n"
    result = await structure_features(VERIFIED, [], ALIASES, generate=fake_gemini(text, []))
    assert len(result.rejected_features) == 1
    assert result.raw_output == text


@pytest.mark.parametrize("text", ["not json", "", "[1, 2]", '{"features": "none"}'])
async def test_unusable_output_is_a_model_error(text):
    with pytest.raises(ModelError):
        await structure_features(VERIFIED, [], ALIASES, generate=fake_gemini(text, []))


async def test_gemini_failure_propagates():
    async def failing(*args, **kwargs):
        raise ModelError("Gemini API error 429")

    with pytest.raises(ModelError, match="429"):
        await structure_features(VERIFIED, [], ALIASES, generate=failing)


def test_build_contents_without_a_file():
    projection, listing, _ = build_contents([], {"dimensions": []})
    assert projection.startswith("PROJECTION: not given")
    assert listing == "VERIFIED FACTS:\n(no verified facts)"


# ── prompt and Gemini schema ────────────────────────────────────────────────
def test_prompt_lists_every_feature_type_with_its_params():
    prompt = load_system_prompt()
    assert "{feature_type_table}" not in prompt
    for t in FEATURE_TYPES:
        assert f"- {t} (" in prompt
    assert (
        "- POCKET (Pocket (closed)): required length, width, depth; optional corner_radius"
        in prompt
    )


def test_gemini_schema_has_no_additional_properties():
    """Gemini rejects `additionalProperties` in a response schema."""
    assert "additionalProperties" not in json.dumps(GeminiPartModel.model_json_schema())


# ── PART_MODEL_GEMINI_MODEL (Part A 2) ──────────────────────────────────────
class _APIError(Exception):
    pass


class _Calls(list):
    """The models called, in order; .temperatures: the temperature of each call."""

    def __init__(self):
        super().__init__()
        self.temperatures = []


@pytest.fixture
def gemini_calls(monkeypatch):
    """Module 1's retry helper replaced: records the model of every call."""
    from google.genai import errors as genai_errors

    from app.services.extraction import gemini_extractor

    calls, plan = _Calls(), {}

    async def fake_retries(model, contents, deadline, system_prompt, schema, **kwargs):
        calls.append(model)
        calls.temperatures.append(kwargs.get("temperature"))
        outcome = plan.get(model, "ok")
        if isinstance(outcome, int):
            raise genai_errors.APIError(outcome, {"error": {"message": "busy"}})
        return FakeResponse(outcome if outcome != "ok" else json.dumps(GOOD))

    monkeypatch.setattr(gemini_extractor, "_generate_with_retries", fake_retries)
    monkeypatch.setattr(gemini_extractor, "_log_usage", lambda *a, **k: None)
    return calls, plan


@pytest.mark.parametrize(
    "configured, expected",
    [(None, "gemini-3.5-flash-lite"), ("gemini-3.5-flash", "gemini-3.5-flash")],
)
async def test_structuring_uses_the_configured_model(
    monkeypatch, gemini_calls, configured, expected
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(settings, "PART_MODEL_GEMINI_MODEL", configured)
    result = await structure_features(VERIFIED, [], ALIASES)
    assert gemini_calls[0] == [expected]
    assert result.model == expected


def test_empty_setting_means_the_default_model():
    from app.core.config import Settings

    assert Settings(PART_MODEL_GEMINI_MODEL="").PART_MODEL_GEMINI_MODEL is None


async def test_overloaded_model_falls_back_like_module_1(monkeypatch, gemini_calls):
    from app.core.config import settings

    calls, plan = gemini_calls
    monkeypatch.setattr(settings, "PART_MODEL_GEMINI_MODEL", "strong")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL", "backup")
    plan["strong"] = 503
    result = await structure_features(VERIFIED, [], ALIASES)
    assert calls == ["strong", "backup"] and result.model == "backup"
    assert calls.temperatures == [0, 0]  # the fallback call too


async def test_structuring_asks_for_temperature_0(gemini_calls):
    """Part A 2: the real call path passes temperature 0 to Module 1's helper."""
    result = await structure_features(VERIFIED, [], ALIASES)
    assert gemini_calls[0].temperatures == [0.0]
    assert result.temperature == 0.0
    assert result.raw_output == json.dumps(GOOD)


@pytest.mark.parametrize("code", [503, 429, 400])
async def test_api_errors_become_model_errors(monkeypatch, gemini_calls, code):
    from app.core.config import settings

    calls, plan = gemini_calls
    monkeypatch.setattr(settings, "PART_MODEL_GEMINI_MODEL", "strong")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL", None)
    plan["strong"] = code
    with pytest.raises(ModelError, match=f"Gemini API error {code} \\(strong\\)"):
        await structure_features(VERIFIED, [], ALIASES)
    assert calls == ["strong"]


async def test_empty_answer_is_a_model_error(monkeypatch, gemini_calls):
    from app.core.config import settings

    _calls, plan = gemini_calls
    monkeypatch.setattr(settings, "PART_MODEL_GEMINI_MODEL", "strong")
    plan["strong"] = ""
    with pytest.raises(ModelError, match="empty response"):
        await structure_features(VERIFIED, [], ALIASES)


# ── axial position (Part B 2) ───────────────────────────────────────────────
TURNED = {
    "type": "OD_CYLINDER",
    "params": {"diameter": 10, "length": 25},
    "face": "unknown",
    "source_refs": ["dimensions[0]", "dimensions[1]", "dimensions[2]"],
    "confidence": "high",
}


@pytest.mark.parametrize(
    "axial, kept",
    [
        ({"from_end": "left", "distance_mm": 60}, True),  # 60 is dimensions[2]
        ({"from_end": "right", "distance_mm": 0}, True),  # starts at that end
        # an invented distance is cleared, not rejected (see below); a bad end is rejected
        ({"from_end": "middle", "distance_mm": 0}, False),
        (None, True),
    ],
)
def test_axial_position_is_traced_like_any_number(axial, kept):
    result = check({"features": [TURNED | {"axial_position": axial}]})
    assert (len(result.part.features) == 1) is kept
    if kept:
        got = result.part.features[0].location.axial_position
        assert (got.model_dump(include={"from_end", "distance_mm"}) if got else None) == axial
        assert got is None or got.basis == "model"  # Gemini's reading
    elif axial["from_end"] == "left":
        assert "from_end" in result.rejected_features[0].reasons[0]


def test_an_untraceable_axial_position_is_cleared_not_rejected():
    """Part A 3: like a location note - cleared, confidence low, a note; the gate asks."""
    result = check(
        {"features": [TURNED | {"axial_position": {"from_end": "left", "distance_mm": 42}}]}
    )
    assert result.rejected_features == []
    od = result.part.features[0]
    assert (od.location.axial_position, od.confidence) == (None, "low")
    assert od.params.diameter == 10 and od.params.length == 25  # the rest is kept
    assert [n for n in result.notes if n.startswith("F1 ") and " cleared " in n] == [
        (
            "F1 (OD_CYLINDER): axial position cleared and confidence set to low - "
            "axial_position.distance_mm: 42 not in its source facts (it was: 42 mm from the left "
            "end). Enter the axial position."
        )
    ]
    issues = gate_issues(result.part, None)
    assert any(i.code == "AXIAL_POSITION_MISSING" and i.feature_id == "F1" for i in issues)


def test_axial_position_and_note_are_both_cleared_with_one_note_each():
    result = check(
        {
            "features": [
                TURNED
                | {
                    "axial_position": {"from_end": "right", "distance_mm": 42},
                    "location_note": "77 from shoulder",
                }
            ]
        }
    )
    od = result.part.features[0]
    assert (od.location.axial_position, od.location.note, od.confidence) == (None, "", "low")
    f1 = [n for n in result.notes if n.startswith("F1 ") and " cleared " in n]
    assert [n.split(" cleared")[0] for n in f1] == [
        "F1 (OD_CYLINDER): location note",
        "F1 (OD_CYLINDER): axial position",
    ]


# ── a param from a fact its own text or tolerance contradicts ───────────────
def test_a_param_from_a_value_its_own_text_contradicts_is_cleared():
    """d2 (the depth) was edited to 30 in review, its text still reads 25: a HOLE depth of
    30 comes only from that contradicted value."""
    verified = copy.deepcopy(VERIFIED)
    verified["dimensions"][1]["value"] = 30
    result = check(with_feature(0, params={**HOLE["params"], "depth": 30}), verified=verified)
    assert result.rejected_features == []
    hole = next(f for f in result.part.features if f.type == "HOLE")
    assert hole.params.depth is None and hole.confidence == "low"
    assert any(
        n.startswith(f"{hole.id} (HOLE): param depth cleared")
        and "30 comes from dimensions[1] (its value 30 is not in its own text '25')" in n
        for n in result.notes
    )


def test_a_param_from_a_value_outside_its_limits_is_cleared():
    verified = copy.deepcopy(VERIFIED)
    verified["dimensions"][0]["raw_text"] = "Ø10 12.02-11.98"
    verified["features"][0]["raw_text"] = "Ø12"  # else the callout's own text states 10
    verified["tolerances"][0] = {"id": "t1", "tol_type": "limits", "upper": 12.02,
                                 "lower": 11.98, "dimension_ref": "d1",
                                 "raw_text": "12.02-11.98"}  # fmt: skip
    result = check(GOOD, verified=verified)
    hole = next(f for f in result.part.features if f.type == "HOLE")
    assert hole.params.diameter is None
    assert any("10 comes from dimensions[0] (its value 10 is outside its tolerance 11.98 to "
               "12.02)" in n for n in result.notes)  # fmt: skip


def test_a_contradicted_number_another_cited_fact_states_is_kept():
    """d6 (the location, 20) is sound; d5 (a length, 20) is edited from '25'... the HOLE cites
    both: 20 is still stated by a sound fact, so nothing is cleared."""
    verified = copy.deepcopy(VERIFIED)
    verified["dimensions"][4]["raw_text"] = "25"  # d5 value 20, text 25
    feature = HOLE | {"type": "HOLE", "params": {"diameter": 10, "depth": 20},
                      "source_refs": [*HOLE["source_refs"], "dimensions[4]"],
                      "location_note": ""}  # fmt: skip
    result = check(GOOD | {"features": [feature]}, verified=verified)
    hole = result.part.features[0]
    assert hole.params.depth == 20
    assert not any("param depth cleared" in n for n in result.notes)


# ── a tolerance / finish fact that does not make a valid entry ──────────────
def test_an_invalid_tolerance_fact_is_left_out_and_the_feature_kept():
    verified = copy.deepcopy(VERIFIED)
    verified["tolerances"][0]["tol_type"] = "bogus"
    result = check(GOOD, verified=verified)
    assert result.rejected_features == []
    hole = next(f for f in result.part.features if f.type == "HOLE")
    assert hole.tolerances == [] and "tolerances[0]" in hole.source_refs
    assert any(
        n.startswith(f"{hole.id} (HOLE): tolerances[0]: ")
        and "left out of its tolerances / surface finishes" in n
        for n in result.notes
    )
