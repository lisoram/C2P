"""
Module 4: how the drawing's hardness (part model, material.heat_treatment) changes what a
part is planned with. Pure functions. Agreed for Module 2.5 Phase D:

1. 45 HRC or more (the Module 3 reference resolver's line) is planned as ISO group H, the
   tooling data's hardened materials; a range counts by its top value, with a note to check.
2. HB or HV values are not converted: the group is not changed, and the plan says so.
3. Surface-only hardening (case, induction, nitride) does not make the whole part hard.
4. A hardened part is planned as machined while hard, and the plan asks to check that.

Each case that needs a person is a plan warning, so it is a review item. No heat treatment in
the part model: nothing changes.
"""

from dataclasses import replace

from app.schemas.part_model import HeatTreatment
from app.services.process_plan.rulebook import MaterialGroup

HARD_HRC = 45
HARD_GROUP = "H"
_SURFACE = {
    "case_harden": "case hardening",
    "induction_harden": "induction hardening",
    "nitride": "nitriding",
}
_SOFTENING = frozenset({"anneal", "normalise", "stress_relieve"})  # nothing to ask about


def apply_hardness(
    material: MaterialGroup | None, treatment: HeatTreatment | None
) -> tuple[MaterialGroup | None, list[str]]:
    """(the material to plan with, the plan warnings)."""
    if treatment is None:
        return material, []
    values = [v for v in (treatment.hardness_min, treatment.hardness_max) if v is not None]
    unit = treatment.hardness_unit
    shown = "–".join(dict.fromkeys(f"{v:g}" for v in values))
    if unit:
        shown = f"{shown} {unit}"
    surface = [words for p, words in _SURFACE.items() if p in treatment.processes]
    if surface:
        given = f" ({shown})" if values else ""
        return material, [
            f"The drawing asks for {' and '.join(surface)}{given}, which hardens the surface "
            "only, so the whole part is not planned as hardened. Check which surfaces are hard "
            "and whether they are machined afterwards."
        ]
    if not values:
        if treatment.processes and set(treatment.processes) <= _SOFTENING:
            return material, []
        return material, [
            "The drawing gives a heat treatment but no single hardness value, so hardness does "
            "not change how the part is planned. Check the drawing."
        ]
    if unit != "HRC":
        return material, [
            f"The drawing gives hardness {shown}, which is not converted to HRC, so it does not "
            "change how the part is planned. If the part is 45 HRC or harder, choose the "
            "methods and tools for hardened steel by hand."
        ]
    if max(values) < HARD_HRC:
        return material, []
    warning = (
        f"The drawing gives hardness {shown}, so the part is planned as hardened steel (ISO "
        "group H) and as machined after hardening. Check whether it is machined before "
        "hardening. Tools the tooling data does not rate for hardened steel may still be "
        "chosen: check them."
    )
    if min(values) < HARD_HRC:
        warning += f" The range starts below {HARD_HRC} HRC: check it."
    if material is not None:
        material = replace(material, iso_group=HARD_GROUP, hardness_hrc_typ=round(max(values)))
    return material, [warning]


def as_planned(material: MaterialGroup | None, iso_group: str | None) -> MaterialGroup | None:
    """The material of a saved plan: in the ISO group the plan was made with."""
    if material is None or iso_group is None or material.iso_group == iso_group:
        return material
    return replace(material, iso_group=iso_group)
