"""
Module 2.5 Phase D: hardness is carried from the verified drawing into the part model as
written - no scale is converted and nothing is guessed. Made-up data only.
"""

import pytest

from app.schemas.part_model import PartMaterial
from app.services.part_model.material import heat_treatment, resolve_material


def item(kind="heat_treatment", **fields):
    return {"item_kind": kind, "raw_text": "note", "source": "notes_area"} | fields


def read(*items):
    notes: list[str] = []
    return heat_treatment(list(items), notes), notes


@pytest.mark.parametrize("unit", ["HRC", "HB", "HV"])
def test_hardness_is_copied_in_its_own_scale(unit):
    h, notes = read(item(process="harden", hardness_min=40, hardness_max=45, hardness_unit=unit))
    assert (h.hardness_min, h.hardness_max, h.hardness_unit) == (40, 45, unit)
    assert h.processes == ["harden"] and notes == []


def test_no_hardness_on_the_drawing_is_left_empty():
    assert read(item("base_material", grade="EN8")) == (None, [])
    assert resolve_material({"material": [item("base_material", grade="EN8")]}, {}).heat_treatment is None  # fmt: skip


def test_a_heat_treatment_without_a_number_keeps_the_process_and_is_flagged():
    h, notes = read(item(process="case_harden"))
    assert (h.processes, h.hardness_min, h.hardness_max) == (["case_harden"], None, None)
    assert "without a hardness value" in notes[0]


def test_different_hardness_values_are_not_picked_between():
    h, notes = read(
        item(hardness_min=58, hardness_unit="HRC"), item(hardness_min=30, hardness_unit="HRC")
    )
    assert h.hardness_min is None and "different values" in notes[0]


def test_a_missing_scale_is_flagged():
    h, notes = read(item(hardness_min=50))
    assert h.hardness_unit is None and "scale" in notes[0]


def test_a_part_model_stored_before_reads_with_no_heat_treatment():
    assert PartMaterial.model_validate({"material_code": "EN8_C40"}).heat_treatment is None
