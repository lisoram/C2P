"""Module 2.5 Phase D (2B): when the drawing's hardness changes the material a plan uses."""

import pytest

from app.schemas.part_model import HeatTreatment
from app.services.process_plan.hardness import apply_hardness, as_planned
from app.services.process_plan.rulebook import MaterialGroup

SOFT = MaterialGroup("EN24", "P", 30)


def _apply(**treatment):
    return apply_hardness(SOFT, HeatTreatment(**treatment))


def test_no_heat_treatment_changes_nothing():
    assert apply_hardness(SOFT, None) == (SOFT, [])


@pytest.mark.parametrize("hrc", [45, 60])
def test_hardened_is_planned_as_group_h_and_flagged(hrc):
    material, warnings = _apply(hardness_min=hrc, hardness_unit="HRC")
    assert (material.iso_group, material.hardness_hrc_typ) == ("H", hrc)
    assert len(warnings) == 1 and "machined after hardening" in warnings[0]


def test_below_45_hrc_changes_nothing():
    assert _apply(hardness_min=28, hardness_max=32, hardness_unit="HRC") == (SOFT, [])


def test_a_range_across_45_counts_by_its_top_value():
    material, warnings = _apply(hardness_min=42, hardness_max=48, hardness_unit="HRC")
    assert (material.iso_group, material.hardness_hrc_typ) == ("H", 48)
    assert "starts below 45 HRC" in warnings[0]


@pytest.mark.parametrize("unit", ["HB", "HV", "other", None])
def test_other_scales_are_not_converted(unit):
    material, warnings = _apply(hardness_min=600, hardness_unit=unit)
    assert material == SOFT
    assert "not converted" in warnings[0]


@pytest.mark.parametrize("process", ["case_harden", "induction_harden", "nitride"])
def test_surface_hardening_does_not_switch(process):
    material, warnings = _apply(processes=[process], hardness_min=60, hardness_unit="HRC")
    assert material == SOFT
    assert "surface" in warnings[0]


def test_a_treatment_without_a_value_is_flagged_unless_it_only_softens():
    assert _apply(processes=["harden_and_temper"])[1]
    assert _apply(processes=["anneal", "stress_relieve"]) == (SOFT, [])


def test_a_saved_plan_keeps_the_group_it_was_made_with():
    assert as_planned(SOFT, "H").iso_group == "H"
    assert as_planned(SOFT, "P") == SOFT
    assert as_planned(None, "H") is None
