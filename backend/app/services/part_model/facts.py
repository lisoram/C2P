"""
Module 2.5: the verified facts of a confirmed verification snapshot, addressed by ref
("dimensions[0]", "notes[2]", ...). Pure functions.

- all_refs(): every fact, in schema order - the set that must end up either in a feature (or
  the material / bounding box) or in unassigned_facts.
- numbers_in(): every number a fact states (numeric fields, and numbers written in its texts,
  e.g. "Kanten gebrochen 0,5 x 45°" -> 0.5, 45). A value in the part model is traceable only if
  it is one of the numbers of the facts it references.
- describe_facts(): the facts as the prompt shows them, one per line, with Module 1's links
  (feature_ref, dimension_ref: item ids) rewritten as refs.
"""

import json
import math
import re
from collections.abc import Iterable
from typing import Literal

from app.core.units import MM_PER_INCH, N_GRADE_RA_UM, RA_SERIES_UIN_TO_UM, UM_PER_UIN
from app.schemas.part_model import FACT_SECTIONS
from app.services.extraction.checks import assign_priorities, is_general_tolerance

_REF = re.compile(rf"^({'|'.join(FACT_SECTIONS)})\[(0|[1-9]\d*)\]$")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_LINK_FIELDS = ("feature_ref", "dimension_ref")
_HIDDEN = ("id", "box_2d", "source")  # ids are replaced by refs; boxes/source are noise
_PRECISION = 6


# 4 decimals: an inch value with 3 decimals converts exactly (0.001" = 0.0254 mm)
_MM_DECIMALS = 4
_N_GRADE_TEXT = re.compile(r"^\s*N\s*(\d{1,2})\s*$", re.IGNORECASE)


def n_grade(finish: dict) -> int | None:
    """The ISO 1302 N grade (1-12) of a surface-finish fact: its text is "N8", or its parameter
    is N_grade with a whole-number value; None otherwise."""
    m = _N_GRADE_TEXT.match(str(finish.get("raw_text") or ""))
    grade = int(m.group(1)) if m else None
    value = finish.get("value")
    if grade is None and finish.get("parameter") == "N_grade" and isinstance(value, int | float):
        grade = int(value) if float(value).is_integer() else None
    return grade if grade in N_GRADE_RA_UM else None


def _to_mm(value, factor: float):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    return round(value * factor, _MM_DECIMALS)


def _uin_to_um(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    if float(value).is_integer() and int(value) in RA_SERIES_UIN_TO_UM:
        return RA_SERIES_UIN_TO_UM[int(value)]
    return round(value * UM_PER_UIN, 3)


def is_inch_drawing(verified: dict) -> bool:
    """More dimensions in inches than in mm."""
    units = [d.get("unit") for d in verified.get("dimensions") or [] if isinstance(d, dict)]
    return units.count("inch") > units.count("mm")


def in_mm(verified: dict) -> dict:
    """
    The facts with every inch length converted to mm (4 decimals) and µin roughness to µm
    (standard Ra series),
    so Gemini copies mm values and never converts. Refs are unchanged (same items, same
    order); converted items get "converted_from". raw_text stays as written.
    - dimensions with unit 'inch': value (secondary_value is a chamfer angle: degrees)
    - tolerances: upper, lower, in the unit of their dimension (dimension_ref), else the
      drawing's
    - threads (depth) and GD&T (value): the drawing's unit; thread size stays as written
    - surface_finish with unit 'uin': value
    - surface_finish that is an N grade ("N8", ISO 1302): parameter Ra, value from the
      N_GRADE_RA_UM table (N8 -> 3.2 µm), converted_from "N_grade"; the text stays "N8"
    """
    out = json.loads(json.dumps(verified))
    inch = is_inch_drawing(verified)
    dims = {d.get("id"): d for d in out.get("dimensions") or [] if isinstance(d, dict)}

    def convert(item: dict, fields: tuple[str, ...], factor: float, unit_from, unit_to):
        for f in fields:
            if f in item:
                item[f] = _uin_to_um(item[f]) if unit_from == "uin" else _to_mm(item[f], factor)
        item["unit"] = unit_to
        item["converted_from"] = unit_from

    for d in dims.values():
        if d.get("unit") == "inch":
            convert(d, ("value",), MM_PER_INCH, "inch", "mm")
    for t in out.get("tolerances") or []:
        if not isinstance(t, dict):
            continue
        ref = dims.get(t.get("dimension_ref"))
        tol_inch = ref.get("converted_from") == "inch" if ref else inch
        if tol_inch:
            convert(t, ("upper", "lower"), MM_PER_INCH, "inch", "mm")
    if inch:
        for th in out.get("threads") or []:
            if isinstance(th, dict) and th.get("depth") is not None:
                convert(th, ("depth",), MM_PER_INCH, "inch", "mm")
        for g in out.get("gdt") or []:
            if isinstance(g, dict) and g.get("value") is not None:
                convert(g, ("value",), MM_PER_INCH, "inch", "mm")
    for s in out.get("surface_finish") or []:
        if not isinstance(s, dict):
            continue
        grade = n_grade(s)
        if grade is not None:
            s.update(
                parameter="Ra", value=N_GRADE_RA_UM[grade], unit="um", converted_from="N_grade"
            )
        elif s.get("unit") == "uin":
            convert(s, ("value",), UM_PER_UIN, "uin", "um")
    return out


def parse_ref(ref: str) -> tuple[str, int] | None:
    m = _REF.match(ref) if isinstance(ref, str) else None
    return (m.group(1), int(m.group(2))) if m else None


def all_refs(verified: dict) -> list[str]:
    return [
        f"{section}[{i}]"
        for section in FACT_SECTIONS
        for i in range(len(verified.get(section) or []))
    ]


# Never required in a feature: the material is always used (PartFeatures.material) and a note
# is read by the planner as text; a general tolerance applies to the whole part.
_NOT_REQUIRED_SECTIONS = ("material", "notes")


def required_refs(verified: dict) -> set[str]:
    """The facts every part model must use or set aside: the P1 items of Module 1's priority
    table (checks.assign_priorities: features, dimensions except chamfer / radius / angle /
    location and title-block ones, tolerances, threads, GD&T), minus the material, notes,
    general tolerances (also a general table row typed plus_minus: checks.is_general_tolerance)
    and GD&T datum markers (kind "datum": not required until Phase D can
    store datums; GD&T frames are required). Surface finishes are P2 there, so not required."""
    excluded = {
        d.get("id")
        for d in verified.get("dimensions") or []
        if isinstance(d, dict) and d.get("source") == "title_block"
    }
    with_ids = {
        k: [x for x in v if isinstance(x, dict) and x.get("id")] if isinstance(v, list) else v
        for k, v in verified.items()
    }
    priorities = assign_priorities(with_ids, excluded)
    out = set()
    for section in FACT_SECTIONS:
        if section in _NOT_REQUIRED_SECTIONS:
            continue
        for i, item in enumerate(verified.get(section) or []):
            if not isinstance(item, dict) or priorities.get(item.get("id")) != "P1":
                continue
            if section == "tolerances" and is_general_tolerance(item):
                continue
            if section == "gdt" and item.get("kind") == "datum":
                continue  # a datum marker: not required until Phase D can store datums
            out.add(f"{section}[{i}]")
    return out


def fact_at(verified: dict, ref: str) -> dict | None:
    parsed = parse_ref(ref)
    if parsed is None:
        return None
    section, index = parsed
    items = verified.get(section) or []
    return items[index] if index < len(items) else None


def _numbers_of_text(text: str) -> set[float]:
    return {float(n.replace(",", ".")) for n in _NUMBER.findall(text)}


def number_key(value: float) -> float:
    return round(abs(float(value)), _PRECISION)


def numbers_in(fact: dict) -> set[float]:
    """Every number the fact states, as absolute values (a lower deviation -0.1 -> 0.1).
    For a fact converted to mm (in_mm) its raw_text is skipped: it holds the inch numbers.
    Ids and links (feature_ref "f3", dimension_ref "d8") are not numbers of the drawing."""
    found: set[float] = set()
    if isinstance(fact, dict) and "converted_from" in fact:
        fact = {k: v for k, v in fact.items() if k != "raw_text"}

    def walk(value):
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)) and math.isfinite(value):
            found.add(number_key(value))
        elif isinstance(value, str):
            found.update(number_key(n) for n in _numbers_of_text(value))
        elif isinstance(value, dict):
            for k, v in value.items():
                # a link is an item id ("d8"), not a number the drawing states
                if k not in _HIDDEN and k not in _LINK_FIELDS:
                    walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    walk(fact)
    return found


def numbers_of(verified: dict, refs: Iterable[str]) -> set[float]:
    found: set[float] = set()
    for ref in refs:
        fact = fact_at(verified, ref)
        if fact is not None:
            found |= numbers_in(fact)
    return found


def numbers_in_text(text: str | None) -> set[float]:
    return {number_key(n) for n in _numbers_of_text(text or "")}


def _id_to_ref(verified: dict) -> dict[str, str]:
    mapping = {}
    for section in FACT_SECTIONS:
        for i, item in enumerate(verified.get(section) or []):
            if isinstance(item, dict) and item.get("id"):
                mapping.setdefault(str(item["id"]), f"{section}[{i}]")
    return mapping


def ref_of_id(verified: dict, item_id: object) -> str | None:
    """The ref (dimensions[3]) of a Module 1 item id (d4), or None."""
    return _id_to_ref(verified).get(str(item_id)) if item_id is not None else None


def describe_facts(verified: dict) -> str:
    ids = _id_to_ref(verified)
    lines = []
    for ref in all_refs(verified):
        fact = fact_at(verified, ref)
        shown = (
            {k: v for k, v in fact.items() if k not in _HIDDEN} if isinstance(fact, dict) else fact
        )
        if isinstance(shown, dict):
            for field in _LINK_FIELDS:
                if field in shown:
                    shown[field] = ids.get(str(shown[field]), shown[field])
        lines.append(f"{ref}: {json.dumps(shown, ensure_ascii=False, sort_keys=True)}")
    return "\n".join(lines) if lines else "(no verified facts)"


def links(verified: dict) -> dict[str, list[str]]:
    """Module 1's links, by ref: target ref -> refs of the facts whose feature_ref or
    dimension_ref points at it (e.g. "features[1]" -> ["dimensions[15]", "surface_finish[0]"])."""
    ids = _id_to_ref(verified)
    out: dict[str, list[str]] = {}
    for ref in all_refs(verified):
        fact = fact_at(verified, ref)
        if not isinstance(fact, dict):
            continue
        for field in _LINK_FIELDS:
            target = ids.get(str(fact.get(field))) if fact.get(field) is not None else None
            if target and target != ref:
                out.setdefault(target, []).append(ref)
    return out


# within the projection field, the word is enough ("FIRST ANGLE", "1st", "ISO E" = first)
_FIRST_ANGLE = re.compile(r"\b(FIRST|1ST)\b|\bISO[\s-]*E\b|\bMETHOD[\s-]*E\b", re.IGNORECASE)
_THIRD_ANGLE = re.compile(r"\b(THIRD|3RD)\b|\bISO[\s-]*A\b|\bMETHOD[\s-]*A\b", re.IGNORECASE)


def projection(verified: dict) -> Literal["first", "third"] | None:
    """The drawing's projection from the verified title-block metadata ("THIRD ANGLE",
    "1st angle projection", "ISO E"...); None when it is missing or unclear (both named)."""
    texts = [
        " ".join(str(m.get(k) or "") for k in ("raw_text", "value"))
        for m in verified.get("metadata") or []
        if isinstance(m, dict) and m.get("key") == "projection"
    ]
    text = " ".join(texts).replace("_", " ")
    first, third = bool(_FIRST_ANGLE.search(text)), bool(_THIRD_ANGLE.search(text))
    return "first" if first and not third else "third" if third and not first else None
