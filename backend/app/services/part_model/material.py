"""
Module 2.5: the part's material, from the verified `material` section - no Gemini involved.

Each base material is matched against the tooling database, in two rounds:

1. exact: the grade (with its condition), the grade with the family in front
   ("aluminium" + "6061-T6"), and the drawing's raw text are compared - normalised (case,
   spaces, hyphens, dots, slashes, brackets ignored) - with the tooling `material_aliases` and
   with each material's own code, common name, AISI/SAE, EN name, EN number and UNS;
2. without the temper / condition: only if round 1 found nothing, the grade without its
   temper ("6061-T6" -> "6061", "C45+QT" -> "C45") is tried the same way. A material found this
   way gets a note: the drawing's temper must be checked against the tooling material.

The family (aluminium, steel, ...) narrows the matches to that family's tooling categories.
A drawing that only names the family ("STEEL") matches through the shop's own aliases if the
tooling data has one (STEEL -> GENERIC_STEEL); otherwise every material of the family is a
candidate and the user picks.

Exactly one tooling material -> it is used. Several -> none is chosen: they are listed in
`candidates` and the user picks. None -> the user picks from the whole list.
All material facts (base material and heat treatment) are the material's source_refs.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from app.schemas.part_model import HeatTreatment, PartMaterial

_NORMALISE = re.compile(r"[\s\-\._/()+,]")
# a temper / condition written after the grade: 6061-T6, 7075-T651, 1050-H14, 6082 O,
# C45+QT, 42CrMo4+QT, EN8 (normalised) ...
_TEMPER = re.compile(
    r"^(?P<grade>.+?)[\s\-]*(?:(?:T|H)\d{1,4}|O|F|\+\s*[A-Z]{1,3})$", re.IGNORECASE
)

# extraction family -> tooling materials.category values it covers
FAMILY_CATEGORIES: dict[str, tuple[str, ...]] = {
    "aluminium": ("aluminium_wrought", "aluminium_cast"),
    "steel": ("carbon_steel", "alloy_steel", "free_cutting_steel", "hardened_steel"),
    "stainless_steel": (
        "stainless_austenitic",
        "stainless_duplex",
        "stainless_ferritic",
        "stainless_martensitic",
        "stainless_ph",
    ),
    "tool_steel": ("tool_steel",),
    "cast_iron": ("grey_cast_iron", "ductile_cast_iron", "chilled_cast_iron"),
    "copper_alloy": ("copper", "copper_alloy"),
    "titanium": ("titanium",),
}
_MATERIAL_FIELDS = ("material_code", "common_name", "aisi_sae", "en_name", "en_number", "uns")


def normalise_alias(text: str) -> str:
    """Same as `norm` in tools/tooling_db/resolve_feature.py (how aliases are stored), plus
    '+' and ',' (C45+QT, 'ALUMINIUM, 6061')."""
    return _NORMALISE.sub("", text.upper())


@dataclass(frozen=True)
class MaterialLookup:
    """The tooling vocabulary for matching: aliases (alias_normalized -> material_code) and the
    materials rows (dicts with material_code, category and the _MATERIAL_FIELDS)."""

    aliases: Mapping[str, str] = field(default_factory=dict)
    materials: Sequence[Mapping[str, object]] = ()

    def __bool__(self) -> bool:
        return bool(self.aliases or self.materials)

    def index(self) -> dict[str, set[str]]:
        """normalised name -> material codes (aliases and the materials' own names)."""
        out: dict[str, set[str]] = {}
        for alias, code in self.aliases.items():
            out.setdefault(alias, set()).add(code)
        for m in self.materials:
            for f in _MATERIAL_FIELDS:
                value = m.get(f)
                if isinstance(value, str) and value.strip():
                    out.setdefault(normalise_alias(value), set()).add(str(m["material_code"]))
        return out

    def categories(self) -> dict[str, str]:
        return {str(m["material_code"]): str(m.get("category") or "") for m in self.materials}


def _as_lookup(lookup: "MaterialLookup | Mapping[str, str]") -> MaterialLookup:
    return lookup if isinstance(lookup, MaterialLookup) else MaterialLookup(aliases=lookup)


def strip_temper(grade: str) -> str | None:
    m = _TEMPER.match(grade.strip())
    return m.group("grade").strip() if m and m.group("grade").strip() else None


def _keys(item: dict, *, without_temper: bool) -> list[str]:
    grade, condition, raw = item.get("grade"), item.get("condition"), item.get("raw_text")
    family = item.get("family") if item.get("family") not in (None, "other", "plastic") else None
    texts: list[str] = []
    if without_temper:
        bare = strip_temper(grade) if grade else None
        if bare:
            texts += [bare] + ([f"{family} {bare}"] if family else [])
    else:
        if grade and condition:
            texts.append(f"{grade}{condition}")
        if grade:
            texts += [grade] + ([f"{family} {grade}"] if family else [])
        if raw:
            texts.append(raw)
    return [k for k in dict.fromkeys(normalise_alias(t) for t in texts) if k]


def _in_family(codes: set[str], family: str | None, categories: Mapping[str, str]) -> set[str]:
    allowed = FAMILY_CATEGORIES.get(family or "")
    if not allowed or not categories:
        return codes
    return {c for c in codes if categories.get(c, "") in allowed}


def _matches(keys: Iterable[str], index: Mapping[str, set[str]]) -> set[str]:
    out: set[str] = set()
    for k in keys:
        out |= index.get(k, set())
    return out


@dataclass
class _Resolved:
    codes: set[str]
    without_temper: bool = False


def _resolve_item(item: dict, index, categories) -> _Resolved:
    family = item.get("family")
    for without_temper in (False, True):
        codes = _in_family(
            _matches(_keys(item, without_temper=without_temper), index), family, categories
        )
        if codes:
            return _Resolved(codes, without_temper)
    if family in FAMILY_CATEGORIES and not item.get("grade"):
        # only the family is known (e.g. "ALUMINIUM"): every material of it is a candidate
        return _Resolved({c for c, cat in categories.items() if cat in FAMILY_CATEGORIES[family]})
    return _Resolved(set())


def heat_treatment(items: list, notes: list[str]) -> HeatTreatment | None:
    """Hardness and heat treatment from the verified material items (heat treatments, and a
    base material that states a hardness). Copied as written; several different hardness
    values are not picked between."""
    told = [
        it
        for it in items
        if isinstance(it, dict)
        and (
            it.get("item_kind") == "heat_treatment"
            or it.get("process")
            or it.get("hardness_min") is not None
            or it.get("hardness_max") is not None
        )
    ]
    if not told:
        return None
    readings = list(
        dict.fromkeys(
            (it.get("hardness_min"), it.get("hardness_max"), it.get("hardness_unit"))
            for it in told
            if it.get("hardness_min") is not None or it.get("hardness_max") is not None
        )
    )
    low, high, unit = readings[0] if len(readings) == 1 else (None, None, None)
    text = "; ".join(dict.fromkeys(t for it in told if (t := it.get("raw_text"))))
    if len(readings) > 1:
        notes.append(
            f"Hardness left empty - the drawing states different values ({text[:120]}). Check "
            "the drawing."
        )
    elif not readings:
        notes.append(
            f"A heat treatment is given without a hardness value ({text[:120]}); hardness left "
            "empty. Check the drawing."
        )
    elif unit in (None, "other"):
        notes.append(f"The hardness scale is not clear ({text[:120]}). Check the drawing.")
    return HeatTreatment(
        processes=list(dict.fromkeys(it["process"] for it in told if it.get("process"))),
        hardness_min=low,
        hardness_max=high,
        hardness_unit=unit,
        raw_text=text[:200] or None,
    )


def resolve_material(
    verified: dict, lookup: "MaterialLookup | Mapping[str, str]", notes: list[str] | None = None
) -> PartMaterial:
    """`lookup`: a MaterialLookup, or only the aliases (alias_normalized -> material_code).
    Notes for the user (match without temper, several matches) are appended to `notes`."""
    lookup = _as_lookup(lookup)
    index, categories = lookup.index(), lookup.categories()
    items = verified.get("material") or []
    refs = [f"material[{i}]" for i in range(len(items))]
    bases = [it for it in items if isinstance(it, dict) and it.get("item_kind") == "base_material"]
    raw_text = "; ".join(t for t in (b.get("raw_text") for b in bases) if t) or None
    notes = notes if notes is not None else []

    resolved = [_resolve_item(b, index, categories) for b in bases]
    found = [r for r in resolved if r.codes]
    codes: set[str] = set.intersection(*(r.codes for r in found)) if found else set()
    if found and not codes:  # two base materials that disagree
        codes = set().union(*(r.codes for r in found))

    material_code, candidates = None, []
    if len(codes) == 1 and len(found) == len(resolved):
        material_code = next(iter(codes))
        if any(r.without_temper for r in found):
            grades = ", ".join(str(b.get("grade")) for b in bases if b.get("grade"))
            notes.append(
                f"Material {material_code} matched from the grade without its temper "
                f"({grades}); check that the temper matches the drawing."
            )
    elif len(codes) > 1:
        candidates = sorted(codes)
        notes.append(
            f"Material: several tooling materials match ({raw_text or 'the drawing'}): "
            f"{', '.join(candidates)}. Pick one before confirming."
        )
    return PartMaterial(
        material_code=material_code,
        raw_text=raw_text[:200] if raw_text else None,
        source_refs=refs,
        candidates=candidates,
        heat_treatment=heat_treatment(items, notes),
    )
