"""
Module 2.5 Phase D: a counterbored hole keeps both depths, taken only from dimensions marked
with the part they size; a missing one is flagged, never guessed; the plan's drill is as long
as the hole is deep. Made-up data only.
"""

import pytest

from app.schemas.part_model import Feature
from app.services.part_model import enrich
from app.services.process_plan.operations import depth_reasons


def dim(value, part=None, dim_type="depth"):
    d = {"dim_type": dim_type, "value": value, "unit": "mm"}
    return d | ({"hole_part": part} if part else {})


def cbore(**params):
    return Feature.model_validate(
        {
            "id": "F1",
            "type": "COUNTERBORED_HOLE",
            "params": params,
            "location": {"face": "top"},
            "source_refs": ["dimensions[0]", "dimensions[1]"],
            "confidence": "high",
        }
    )


def fill(dims, **params):
    notes: list[str] = []
    return enrich.fill_counterbore(cbore(**params), {"dimensions": dims}, notes), notes


def test_both_marked_depths_are_kept():
    f, notes = fill([dim(6.4, "counterbore"), dim(19, "hole")])
    assert (f.params.cbore_depth, f.params.hole_depth, f.confidence) == (6.4, 19, "high")
    assert len(notes) == 2


def test_the_marks_win_over_swapped_readings():
    f, notes = fill([dim(19, "hole"), dim(6.4, "counterbore")], cbore_depth=19, hole_depth=6.4)
    assert (f.params.cbore_depth, f.params.hole_depth) == (6.4, 19)
    assert any("Gemini had 19" in n for n in notes)


def test_unmarked_depths_are_left_empty_and_flagged():
    f, notes = fill([dim(6.4), dim(19)], cbore_depth=6.4, hole_depth=19)
    assert (f.params.cbore_depth, f.params.hole_depth, f.confidence) == (None, None, "low")
    assert len(notes) == 2 and all("left empty" in n for n in notes)


def test_two_different_depths_for_one_part_are_not_picked_between():
    f, notes = fill([dim(6, "hole"), dim(19, "hole")])
    assert f.params.hole_depth is None
    assert any("different depths" in n for n in notes)


def test_a_through_hole_has_no_depth_to_ask_for():
    f, notes = fill([dim(6.4, "counterbore"), dim(11, dim_type="diameter")], through=True)
    assert (f.params.hole_depth, f.params.through) == (None, True)
    assert not any("hole depth" in n for n in notes)


@pytest.mark.parametrize("dims", [[dim(19, "counterbore"), dim(6.4, "hole")]])
def test_a_counterbore_deeper_than_its_hole_is_low_confidence(dims):
    f, notes = fill(dims)
    assert f.confidence == "low" and any("swapped" in n for n in notes)


def test_the_plan_asks_about_missing_depths_only():
    assert len(depth_reasons(cbore())) == 2
    assert depth_reasons(cbore(cbore_depth=6.4, hole_depth=19)) == []
    assert depth_reasons(cbore(cbore_depth=6.4, through=True)) == []
