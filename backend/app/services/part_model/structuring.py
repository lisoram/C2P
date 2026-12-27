"""
Module 2.5, Step 4: feature structuring. Gemini groups the verified facts of a confirmed
verification snapshot into features; this module checks everything it returns.

    original file + verified facts --Gemini--> features, bounding box
    material: from the verified material section (material.py), not from Gemini

Checks on Gemini's output. A feature is kept whenever it can be: what fails a check is
cleared, the feature's confidence set to low and a generation note says why (the confirm
gate then asks for a cleared required param). Only a feature with no valid source_ref, or
one that is not a feature at all (not an object, unknown type, a field that cannot be
cleared), is NOT stored: it is returned in `rejected_features` with the reasons, and logged;
its facts become unassigned (and block confirmation when required: see gate.py).
- every source_ref exists in the verified facts (spec): a ref that does not is dropped
  (confidence low), a ref listed twice is kept once; with no valid ref left: rejected;
- every number in the feature's params and thread size is a number of the facts it cites -
  so no value is invented. A number in another verified fact (Gemini took it from the wrong
  fact: the overall length as a bore depth), a number as written in inch, or a number in no
  verified fact at all: that param is cleared, and the note names where the number is;
- a param whose number is a cited fact's value that its own raw text or its linked limits
  tolerance contradicts (Module 1's checks 18 / 19 on the snapshot: a value edited in review
  whose text was left as read) is cleared, the note names the fact;
- the feature is valid against the Feature model (ranges...): the params / location fields
  an error names are cleared and the feature validated once more. A tolerance or finish fact
  that does not make a valid entry is left out of `tolerances` / `surface_finishes` (a note);
  the ref stays in source_refs.
A feature's tolerances and surface finishes are not written by Gemini: they are built here
from the tolerance / finish facts it references, numbers in mm (µm for roughness) and the
drawing's text kept with its unit (`text_unit`), so no number has an unclear unit.
The bounding box gets the same checks; if it fails it is left out (a note says why) and
the confirm gate asks the user for it. Each side is then set to the largest size its
tolerance allows (8.54-8.56 -> 8.56; Ø51 +0.1 -> 51.1), so the stock holds every accepted part.

`unassigned_facts` is computed, not taken from Gemini: every verified fact that is not used
by the material, the bounding box or a kept feature. So nothing silently disappears. The
required ones among them (`unassigned_required`: facts.required_refs, Module 1's P1 items)
block confirmation until each is assigned to a feature or set aside with a reason.

A location note or an axial position with a number that is not in the facts (e.g. the
drawing's inch text "2.75 [69.9]" in a note) does not reject the feature: that field is
cleared, the feature's confidence is set to low and the generation notes say why. A cleared
axial position is then asked for by the confirm gate (AXIAL_POSITION_MISSING on a turned
feature; on a round part a hole/chamfer needs a face or an axial position).

Gemini's answer is kept exactly as returned (`raw_output`, the response text, before any
check) so a feature can be traced back to what Gemini said. Gemini is called at temperature 0.

After the checks, each kept feature is completed from the verified data (enrich.py); every
change is a generation note:
- facts the verified data links to the feature's facts (Module 1's feature_ref /
  dimension_ref), when only this feature cites them, are attached to its source_refs;
- a depth that a cited fact gives (a thread depth, or a dimension of dim_type "depth") but
  Gemini left empty is filled - only when the cited facts give exactly one depth;
- a counterbored hole's `cbore_depth` and `hole_depth` are taken only from cited depth
  dimensions marked with the part they size (`hole_part`); unmarked ones are left empty;
- `quantity` = the count its facts state: a cited Module 1 feature's count, or "NX" in a
  feature, thread or note it cites or is linked to (19X GROOVES -> 19; default 1);
- a HOLE in the same callout as a thread (its tap drill) is merged into the threaded hole:
  its facts become the thread's source refs (the tooling has no tap-drill param);
- the face is checked against where Gemini read it (`face_view`, and `face_view_edge` for a
  feature cut into an edge of that view's outline): no view caps the confidence at medium, a
  face that does not match sets it to low. The face is not changed. `face_view` and
  `face_view_edge` are required (nullable) in the schema, so Gemini answers them every time;
- turned features placed from what the verified dimensions span (axis.place_from_spans,
  Phase C): the worked-out position (basis 'dimensions') and length / depth replace
  Gemini's, with a note giving both; the dimensions used become position_refs;
- impossible geometry (two outside diameters over one axial zone, a bore not smaller than
  its OD, a feature longer or larger than the part): confidence low + a note, not a block.
- recesses (axis.recesses) are computed from the placed features.
`position_refs` are the dimensions that locate the feature; they may trace its location
note, never its params. They count as used, so they are not unassigned.

The material is resolved from the structured family + grade (material.py): one tooling
material is used, several are listed as `candidates` for the user, never picked silently.

Feature ids are given here (F1, F2, ... in Gemini's order, kept features only).
"""

import json
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from google.genai import errors as genai_errors
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.part_model import (
    CHECK_PARAMS_OF_TYPE,
    FEATURE_TYPE_NAMES,
    FEATURE_TYPES,
    OPTIONAL_PARAMS,
    PARAM_NAMES,
    REQUIRED_PARAMS,
    ROTATIONAL_TYPES,
    BoundingBox,
    Confidence,
    Face,
    Feature,
    FeatureFinish,
    FeatureTolerance,
    FeatureType,
    PartFeatures,
    RejectedFeature,
)
from app.services.extraction import checks, gemini_extractor
from app.services.extraction.errors import ModelError
from app.services.part_model import enrich, facts
from app.services.part_model.axis import place_from_spans, recesses
from app.services.part_model.failures import GenerationFailed, classify, failed
from app.services.part_model.gate import DEVIATION_SHARE
from app.services.part_model.material import MaterialLookup, resolve_material

logger = get_logger(__name__)

PROMPT_VERSION = "part-model-structure-v6"
PROMPT_PATH = Path(__file__).parent / "prompts" / "structure_features.md"
GENERATED_BY = "gemini"
TEMPERATURE = 0.0  # same facts + drawing -> as far as Gemini allows, the same answer

_NUMERIC_PARAMS = tuple(
    p for p in PARAM_NAMES if p not in ("through", "open", "thread_designation", "thread_class")
)
_TEXT_PARAMS = ("thread_designation", "thread_class")


# ── the schema Gemini answers in ─────────────────────────────────────────────
# No extra="forbid" here: Gemini rejects `additionalProperties`. Its answer is checked
# against the strict models (Feature, BoundingBox) afterwards.
class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore")


class GeminiParams(_Loose):
    diameter: float | None = None
    depth: float | None = None
    length: float | None = None
    width: float | None = None
    size: float | None = None
    angle: float | None = None
    through: bool | None = None
    open: bool | None = None
    max_diameter: float | None = None
    corner_radius: float | None = None
    min_concave_radius: float | None = None
    hole_diameter: float | None = None
    cbore_diameter: float | None = None
    cbore_depth: float | None = None
    hole_depth: float | None = None
    csk_diameter: float | None = None
    csk_angle: float | None = None
    thread_designation: str | None = None
    thread_class: str | None = None
    it_grade: int | None = None
    ra: float | None = None
    floor_ra: float | None = None
    flatness: float | None = None
    position_tol: float | None = None


class GeminiAxialPosition(_Loose):
    from_end: Literal["left", "right"]
    distance_mm: float


# Required in the schema (no default), so Gemini must answer them for every feature - null
# when no view shows the face. An answer stored before they were required may lack them:
# check_output fills a missing key with null (_REQUIRED_NULLABLE) before validating.
_REQUIRED_NULLABLE = ("face_view", "face_view_edge")


class GeminiFeature(_Loose):
    type: FeatureType
    params: GeminiParams
    face: Face
    face_view: str | None = Field(
        description="The view the face was read from, as labelled (FRONT VIEW); null only "
        "when the face is unknown or no view shows it"
    )
    face_view_edge: str | None = Field(
        description="The edge of that view's outline the feature is cut into (top, bottom, left, "
        "right); null when the "
        "view looks straight into the feature"
    )
    axial_position: GeminiAxialPosition | None = None
    location_note: str | None = None
    source_refs: list[str]
    position_refs: list[str] = []
    confidence: Confidence


class GeminiBoundingBox(_Loose):
    x: float
    y: float
    z: float
    source_refs: list[str]


class GeminiPartModel(_Loose):
    bounding_box: GeminiBoundingBox | None = None
    features: list[GeminiFeature]


# ── prompt ───────────────────────────────────────────────────────────────────
def feature_type_table() -> str:
    lines = []
    for t in FEATURE_TYPES:
        optional = ", ".join(OPTIONAL_PARAMS[t]) or "-"
        required = ", ".join(REQUIRED_PARAMS[t]) or "-"
        turned = " [turned]" if t in ROTATIONAL_TYPES else ""
        lines.append(
            f"- {t} ({FEATURE_TYPE_NAMES[t]}){turned}: required {required}; optional {optional}"
        )
    return "\n".join(lines)


@lru_cache(maxsize=1)
def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8").replace(
        "{feature_type_table}", feature_type_table()
    )


TASK_INSTRUCTION = (
    "Group the VERIFIED FACTS into features as described in your instructions. "
    "Return only refs from this list."
)


def build_contents(file_contents: list, verified: dict) -> list:
    """The facts are shown in mm (facts.in_mm), whatever unit the drawing uses."""
    listing = facts.describe_facts(facts.in_mm(verified))
    projection = enrich.projection_text(facts.projection(verified))
    return [*file_contents, projection, f"VERIFIED FACTS:\n{listing}", TASK_INSTRUCTION]


# ── checking Gemini's answer ─────────────────────────────────────────────────
def _ref_problems(verified: dict, refs: list) -> list[str]:
    """The bounding box's refs: each must exist, once."""
    problems = []
    if not refs:
        problems.append("it has no source_refs")
    seen = set()
    for ref in refs:
        if ref in seen:
            problems.append(f"source_ref {ref!r} is listed twice")
        seen.add(ref)
        if facts.fact_at(verified, ref) is None:
            problems.append(f"source_ref {ref!r} does not exist in the verified data")
    return problems


def _clean_refs(verified: dict, refs: list) -> tuple[list[str], list["_Cleared"], list[str]]:
    """The source refs that exist, each once; the refs that do not exist (cleared: the feature
    is kept at confidence low when one ref is left) and the refs listed twice (kept once)."""
    valid, missing, twice = [], [], []
    for ref in refs:
        if ref in valid or ref in missing:
            twice.append(ref)
        elif facts.fact_at(verified, ref) is None:
            missing.append(ref)
        else:
            valid.append(ref)
    cleared = [
        _Cleared(
            "source_refs",
            f"source_ref {ref!r}",
            "it does not exist in the verified data",
            repr(ref),
            "Check the feature's facts.",
        )
        for ref in missing
    ]
    return valid, cleared, twice


def _untraceable(what: str, values: set[float], allowed: set[float]) -> list[str]:
    missing = sorted(values - allowed)
    return (
        [f"{what}: {', '.join(f'{v:g}' for v in missing)} not in its source facts"]
        if missing
        else []
    )


def _untraced_params(verified: dict, original: dict, g: GeminiFeature) -> dict[str, set[float]]:
    """Per param: its numbers that are not numbers of the facts it cites (in mm).
    A thread size is a designation as written (3/8-16 UNC), so the original numbers count.
    The location note and the axial position are checked separately (_location_problems)."""
    allowed = facts.numbers_of(verified, g.source_refs)
    as_written = allowed | facts.numbers_of(original, g.source_refs)
    out: dict[str, set[float]] = {}
    for name in _NUMERIC_PARAMS:
        value = getattr(g.params, name)
        if value is not None and facts.number_key(value) not in allowed:
            out[name] = {facts.number_key(value)}
    for name in _TEXT_PARAMS:
        missing = facts.numbers_in_text(getattr(g.params, name)) - as_written
        if missing:
            out[name] = missing
    return out


def _value_problems(verified: dict, original: dict, g: GeminiFeature) -> list[str]:
    """Every param number not in the cited facts, as text ([] = all traceable)."""
    return [
        f"params.{name}: {', '.join(f'{v:g}' for v in sorted(missing))} not in its source facts"
        for name, missing in _untraced_params(verified, original, g).items()
    ]


_HOLDERS_SHOWN = 3
# the facts a param number most likely came from are named first
_HOLDER_ORDER = ("dimensions", "threads", "tolerances", "surface_finish", "gdt", "features")


def _holders(verified: dict, original: dict, numbers: set[float], text_param: bool) -> list[str]:
    """Refs of the verified facts that state all these numbers (as written too, for a thread
    size); sizes (dimensions, threads, tolerances...) first, then callouts, notes, the rest."""
    out = []
    for ref in facts.all_refs(verified):
        have = facts.numbers_of(verified, [ref])
        if text_param:
            have |= facts.numbers_of(original, [ref])
        if numbers <= have:
            out.append(ref)
    order = {section: i for i, section in enumerate(_HOLDER_ORDER)}
    return sorted(out, key=lambda r: order.get(r.split("[")[0], len(order)))


def _was(g: GeminiFeature, name: str) -> str:
    return f"{v:g}" if isinstance(v := getattr(g.params, name), float) else str(v)


def _ask(g: GeminiFeature, name: str) -> str:
    return f"Enter the {name}." if name in REQUIRED_PARAMS[g.type] else "Check it."


def _shown(original: dict, refs: list[str]) -> str:
    """The first refs with their text, for a note."""
    shown = ", ".join(
        f"{r} ({str((facts.fact_at(original, r) or {}).get('raw_text') or '')[:40]!r})"
        for r in refs[:_HOLDERS_SHOWN]
    )
    more = len(refs) - _HOLDERS_SHOWN
    return shown + (f" and {more} more" if more > 0 else "")


def _sort_untraced(verified: dict, original: dict, g: GeminiFeature) -> list["_Cleared"]:
    """A param number in no cited fact is cleared (the confirm gate asks the user when it is
    required) and the feature kept at confidence low. If another verified fact of the drawing
    states it, Gemini took it from the wrong fact: the note names that fact. A number in no
    verified fact at all is invented: the note says so. The feature is never rejected for it."""
    cleared = []
    for name, missing in _untraced_params(verified, original, g).items():
        numbers = ", ".join(f"{v:g}" for v in sorted(missing))
        holders = _holders(verified, original, missing, name in _TEXT_PARAMS)
        as_written = [] if holders else _holders(original, original, missing, False)
        if holders:
            problem = (
                f"{numbers} is not in the facts it cites but in {_shown(original, holders)}, "
                "which it does not cite"
            )
        elif as_written:
            problem = (
                f"{numbers} is a number as written (in inch) in {_shown(original, as_written)}, "
                "not in mm: params are in mm"
            )
        else:
            problem = f"{numbers} is not in any verified fact (not on the drawing)"
        cleared.append(
            _Cleared(f"params.{name}", f"param {name}", problem, _was(g, name), _ask(g, name))
        )
    return cleared


@dataclass
class _Contradiction:
    field: str  # the fact's field whose number is wrong ("value")
    number: float  # that number in mm (number_key), as a param would hold it
    problem: str


def _contradictions(original: dict, mm: dict) -> dict[str, list[_Contradiction]]:
    """Per fact ref: numbers the fact states that its own raw text or its linked limits
    tolerance contradict (Module 1's checks 18 and 19, run on the verified snapshot). A
    snapshot confirmed before those checks blocked confirmation may still hold one."""
    excluded = {
        d.get("id") for d in original.get("dimensions") or [] if d.get("source") == "title_block"
    }
    out: dict[str, list[_Contradiction]] = {}

    def add(item: dict, name: str, problem: str) -> None:
        ref = facts.ref_of_id(original, item.get("id"))
        number = (facts.fact_at(mm, ref) or {}).get(name) if ref else None
        if isinstance(number, int | float) and not isinstance(number, bool):
            out.setdefault(ref, []).append(
                _Contradiction(name, facts.number_key(number), f"{ref} ({problem})")
            )

    for item, name, number in checks.value_text_mismatches(original, excluded):
        text = str(item.get("raw_text") or "")[:40]
        add(item, name, f"its {name} {number:g} is not in its own text {text!r}")
    for d, t in checks.values_outside_tolerance(original, excluded):
        lo, hi = checks.tolerance_limits(t)
        add(d, "value", f"its value {d['value']:g} is outside its tolerance {lo:g} to {hi:g}")
    return out


def _contradicted_params(
    verified: dict, g: GeminiFeature, contradictions: dict[str, list[_Contradiction]]
) -> list["_Cleared"]:
    """A param whose number comes only from a cited fact's contradicted value is cleared: the
    value may be a wrong edit (5.jpeg: a bore read 2.766 in, its value edited to 3.0)."""
    cleared = []
    for name in _NUMERIC_PARAMS:
        value = getattr(g.params, name)
        if value is None:
            continue
        key = facts.number_key(value)
        bad = [c for ref in g.source_refs for c in contradictions.get(ref, []) if c.number == key]
        if not bad:
            continue
        sound = [r for r in g.source_refs if r not in contradictions]
        if key in facts.numbers_of(verified, sound):
            continue  # another cited fact states the number too
        problem = f"{value:g} comes from {bad[0].problem}"
        cleared.append(
            _Cleared(f"params.{name}", f"param {name}", problem, _was(g, name), _ask(g, name))
        )
    return cleared


def _clear(g: GeminiFeature, cleared: list["_Cleared"]) -> GeminiFeature:
    """The cleared fields set to None (params.<name> in the params), confidence low."""
    params = {
        c.field.removeprefix("params."): None for c in cleared if c.field.startswith("params.")
    }
    fields = {c.field: None for c in cleared if not c.field.startswith("params.")}
    update = fields | {"confidence": "low"}
    if params:
        update["params"] = g.params.model_copy(update=params)
    return g.model_copy(update=update)


@dataclass
class _Cleared:
    field: str  # GeminiFeature field that is cleared ("params.length": that param)
    what: str  # for the note: "location note", "axial position", "param length"
    problem: str
    was: str  # the cleared value, as text
    ask: str  # what the user should do


def _edge(text: str | None) -> str | None:
    """Gemini's view edge as one of top/bottom/left/right; anything else is no edge."""
    word = (text or "").strip().lower()
    return word if word in enrich.EDGES else None


_POSITION_DIM_TYPES = ("location", "length")  # a dimension that can place a feature


def _clean_position_refs(
    verified: dict, original: dict, g: GeminiFeature
) -> tuple[GeminiFeature, list[str]]:
    """Position refs that exist; the others are dropped (returned). A dimension Gemini listed
    as both a source and a position ref is a position ref, taken out of source_refs - unless
    it is a size (dim_type diameter, depth...) or a param needs its number (then it stays a
    source ref only)."""
    kept, dropped = [], []
    source = list(g.source_refs)
    for ref in dict.fromkeys(g.position_refs):
        if facts.fact_at(verified, ref) is None:
            dropped.append(ref)
        elif ref not in source:
            kept.append(ref)
        elif (
            len(source) > 1
            and (facts.fact_at(verified, ref) or {}).get("dim_type") in _POSITION_DIM_TYPES
        ):
            without = [r for r in source if r != ref]
            if not _value_problems(
                verified, original, g.model_copy(update={"source_refs": without})
            ):
                source = without
                kept.append(ref)
    return g.model_copy(update={"source_refs": source, "position_refs": kept}), dropped


def _location_problems(verified: dict, g: GeminiFeature) -> list[_Cleared]:
    """Numbers in the location note and the axial position must be numbers of the facts in
    mm - the facts the feature is built from or placed by (position_refs). What fails is
    cleared (not rejected)."""
    allowed = facts.numbers_of(verified, [*g.source_refs, *g.position_refs])
    out = []
    note = _untraceable("location note", facts.numbers_in_text(g.location_note), allowed)
    if note:
        out.append(
            _Cleared(
                "location_note",
                "location note",
                note[0],
                repr((g.location_note or "")[:120]),
                "Check where the feature is.",
            )
        )
    axial = g.axial_position
    if axial is not None and axial.distance_mm != 0:  # 0 = at that end
        problem = _untraceable(
            "axial_position.distance_mm", {facts.number_key(axial.distance_mm)}, allowed
        )
        if problem:
            out.append(
                _Cleared(
                    "axial_position",
                    "axial position",
                    problem[0],
                    f"{axial.distance_mm:g} mm from the {axial.from_end} end",
                    "Enter the axial position.",
                )
            )
    return out


def _nominal(mm: dict, tolerance: dict) -> float | None:
    """The size a tolerance belongs to: its linked dimension's value (mm)."""
    ref = facts.ref_of_id(mm, tolerance.get("dimension_ref"))
    value = (facts.fact_at(mm, ref) or {}).get("value") if ref else None
    return float(value) if isinstance(value, int | float) and value > 0 else None


def _built(make: Callable[[], Any], ref: str, problems: list[str] | None) -> list:
    """One tolerance / finish built from its fact; a fact that does not make a valid entry is
    left out (the reason in `problems`) - the feature itself is kept."""
    try:
        return [make()]
    except ValidationError as exc:
        if problems is not None:
            problems.append(f"{ref}: {'; '.join(_validation_reasons(exc))}")
        return []


def _tolerances(
    refs: list[str], mm: dict, original: dict, problems: list[str] | None = None
) -> list[FeatureTolerance]:
    """From the referenced tolerance facts: numbers in mm, the text as written + its unit."""
    out = []
    for ref in refs:
        if not ref.startswith("tolerances["):
            continue
        fact, raw = facts.fact_at(mm, ref), facts.fact_at(original, ref)
        out += _built(
            lambda fact=fact, raw=raw, ref=ref: FeatureTolerance(
                source_ref=ref,
                tol_type=fact.get("tol_type"),
                fit_code=fact.get("fit_code"),
                upper_mm=fact.get("upper"),
                lower_mm=fact.get("lower"),
                text=(raw.get("raw_text") or None) and raw["raw_text"][:200],
                nominal_mm=_nominal(mm, fact),
                # a fit code (H7) or a general standard has no limits, so its text has no unit
                text_unit=None
                if fact.get("upper") is None and fact.get("lower") is None
                else "inch"
                if fact.get("converted_from") == "inch"
                else "mm",
            ),
            ref,
            problems,
        )
    return out


def _finishes(
    refs: list[str], mm: dict, original: dict, problems: list[str] | None = None
) -> list[FeatureFinish]:
    out = []
    for ref in refs:
        if not ref.startswith("surface_finish["):
            continue
        fact, raw = facts.fact_at(mm, ref), facts.fact_at(original, ref)
        parameter = fact.get("parameter")
        value = fact.get("value") or None
        out += _built(
            lambda fact=fact, raw=raw, ref=ref, parameter=parameter, value=value: FeatureFinish(
                source_ref=ref,
                parameter=parameter,
                value=value,
                unit="um" if value is not None and parameter in ("Ra", "Rz") else None,
                text=(raw.get("raw_text") or None) and raw["raw_text"][:200],
                # an N grade's text ("N8") is a grade number, not a value in a unit
                text_unit=None if fact.get("converted_from") == "N_grade" else raw.get("unit"),
            ),
            ref,
            problems,
        )
    return out


def rebuild_from_facts(feature: Feature, original: dict, mm: dict | None = None) -> Feature:
    """The feature's tolerances and surface finishes built again from its source_refs (as at
    generation), so they always match the facts it cites - also after an edit of its refs or
    for a feature added by hand. A fact that does not make a valid entry is left out."""
    mm = facts.in_mm(original) if mm is None else mm
    return feature.model_copy(
        update={
            "tolerances": _tolerances(feature.source_refs, mm, original),
            "surface_finishes": _finishes(feature.source_refs, mm, original),
        }
    )


def _to_feature(
    g: GeminiFeature, feature_id: str, mm: dict, original: dict, problems: list[str] | None = None
) -> Feature:
    return Feature.model_validate(
        _feature_data(g, feature_id, mm, original, problems), context=CHECK_PARAMS_OF_TYPE
    )


# A Feature validation error at one of these fields is cleared (and validation tried once
# more); an error anywhere else (type, face...) rejects the feature.
_CLEARABLE_LOCATION = {
    "axial_position": ("axial_position", "axial position", "Enter the axial position."),
    "note": ("location_note", "location note", "Check where the feature is."),
    "view": ("face_view", "face view", "Check the face."),
    "view_edge": ("face_view_edge", "face view edge", "Check the face."),
}


def _clearable(g: GeminiFeature, exc: ValidationError) -> list[_Cleared] | None:
    """The fields named by a Feature validation error, to clear; None if one is not clearable."""
    out: dict[str, _Cleared] = {}
    for e in exc.errors():
        loc = [str(x) for x in e["loc"]]
        if len(loc) >= 2 and loc[0] == "params" and loc[1] in PARAM_NAMES:
            name = loc[1]
            out.setdefault(
                f"params.{name}",
                _Cleared(f"params.{name}", f"param {name}", e["msg"], _was(g, name), _ask(g, name)),
            )
        elif len(loc) >= 2 and loc[0] == "location" and loc[1] in _CLEARABLE_LOCATION:
            field_name, what, ask = _CLEARABLE_LOCATION[loc[1]]
            was = getattr(g, field_name)
            out.setdefault(field_name, _Cleared(field_name, what, e["msg"], repr(was)[:120], ask))
        else:
            return None
    return list(out.values()) or None


def _drop_params_not_of_type(g: GeminiFeature) -> tuple[GeminiFeature, list[str]]:
    """Gemini's params that the feature type does not have are dropped, as Gemini's unknown
    keys are (the feature is kept); returned as 'name=value' for a generation note."""
    allowed = set(REQUIRED_PARAMS[g.type] + OPTIONAL_PARAMS[g.type])
    given = g.params.model_dump(exclude_none=True)
    off = {p: v for p, v in given.items() if p not in allowed}
    if not off:
        return g, []
    params = g.params.model_copy(update=dict.fromkeys(off))
    return g.model_copy(update={"params": params}), [f"{p}={v}" for p, v in off.items()]


def _feature_data(
    g: GeminiFeature, feature_id: str, mm: dict, original: dict, problems: list[str] | None = None
) -> dict:
    return {
        "id": feature_id,
        "type": g.type,
        "params": g.params.model_dump(exclude_none=True),
        "tolerances": _tolerances(g.source_refs, mm, original, problems),
        "surface_finishes": _finishes(g.source_refs, mm, original, problems),
        "location": {
            "face": g.face,
            "note": (g.location_note or "")[:200],
            "axial_position": g.axial_position.model_dump() if g.axial_position else None,
            "view": (g.face_view or "").strip()[:200] or None,
            "view_edge": _edge(g.face_view_edge) if g.face_view else None,
            "position_refs": g.position_refs,
        },
        "source_refs": g.source_refs,
        "confidence": g.confidence,
    }


def _validation_reasons(exc: ValidationError) -> list[str]:
    return [f"{'.'.join(map(str, e['loc'])) or 'feature'}: {e['msg']}" for e in exc.errors()]


@dataclass
class StructuringResult:
    part: PartFeatures
    rejected_features: list[RejectedFeature] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    model: str | None = None
    prompt_version: str = PROMPT_VERSION
    generated_by: str = GENERATED_BY
    raw_output: str | None = None  # Gemini's response text exactly as returned
    temperature: float | None = None


def _merge_tap_drills(verified: dict, accepted: list) -> tuple[list, dict[int, list[str]]]:
    """A HOLE that is the tap drill of a threaded feature (enrich.tap_drill_of) is dropped and
    its refs added to the thread's. Returns the entries left and, per thread entry (id of its
    raw answer), a text for each drill merged into it."""
    holes = {
        i: (g.params.diameter, g.source_refs)
        for i, (_, g, _, _) in enumerate(accepted)
        if g.type == "HOLE"
    }
    threads = {
        i: (g.params.thread_designation, g.source_refs)
        for i, (_, g, _, _) in enumerate(accepted)
        if g.type in ("THREADED_HOLE", "THREAD_ID")
    }
    drill_of = enrich.tap_drill_of(verified, holes, threads)
    if not drill_of:
        return accepted, {}
    entries = list(accepted)
    merged: dict[int, list[str]] = {}
    for h, t in drill_of.items():
        raw_t, g_t, cleared_t, dropped_t = entries[t]
        g_h = accepted[h][1]
        source = list(dict.fromkeys([*g_t.source_refs, *g_h.source_refs]))
        position = [
            r for r in dict.fromkeys([*g_t.position_refs, *g_h.position_refs]) if r not in source
        ]
        entries[t] = (
            raw_t,
            g_t.model_copy(update={"source_refs": source, "position_refs": position}),
            cleared_t,
            dropped_t,
        )
        size = f"Ø{g_h.params.diameter:g}" + (
            f" depth {g_h.params.depth:g}" if g_h.params.depth is not None else ""
        )
        merged.setdefault(id(raw_t), []).append(f"{size} ({', '.join(g_h.source_refs)})")
    return [e for i, e in enumerate(entries) if i not in drill_of], merged


def check_output(
    output: Any, verified: dict, aliases: "MaterialLookup | Mapping[str, str]"
) -> StructuringResult:
    """Turn Gemini's parsed JSON into a part model; reject what cannot be traced, then add
    what the verified facts give deterministically (enrich.py)."""
    if not isinstance(output, dict) or not isinstance(output.get("features", []), list):
        raise ModelError("Gemini part-model output is not an object with a features list")
    original, verified = verified, facts.in_mm(verified)  # values are checked in mm
    projection = facts.projection(original)
    contradictions = _contradictions(original, verified)
    contradicted_numbers = {r: {c.number for c in cs} for r, cs in contradictions.items()}

    rejected: list[RejectedFeature] = []
    notes: list[str] = []
    # pass 1: every check on Gemini's own answer
    accepted: list[tuple[Any, GeminiFeature, list[_Cleared], list[str]]] = []
    listed_twice: dict[int, list[str]] = {}  # id(raw answer) -> source refs it listed twice
    for raw in output.get("features") or []:
        try:
            g = GeminiFeature.model_validate(
                dict.fromkeys(_REQUIRED_NULLABLE) | raw if isinstance(raw, dict) else raw
            )
        except ValidationError as exc:
            rejected.append(
                RejectedFeature(feature=_as_dict(raw), reasons=_validation_reasons(exc))
            )
            continue
        refs, ref_cleared, twice = _clean_refs(verified, g.source_refs)
        if not refs:
            reasons = [
                f"source_ref {r!r} does not exist in the verified data" for r in g.source_refs
            ] or ["it has no source_refs"]
            rejected.append(RejectedFeature(feature=_as_dict(raw), reasons=reasons))
            continue
        g = g.model_copy(update={"source_refs": refs})
        if ref_cleared:
            g = g.model_copy(update={"confidence": "low"})
        if twice:
            listed_twice[id(raw)] = list(dict.fromkeys(twice))
        cleared = _contradicted_params(verified, g, contradictions)
        if cleared:
            g = _clear(g, cleared)
        untraced = _sort_untraced(verified, original, g)
        if untraced:
            g = _clear(g, untraced)
        g, dropped = _clean_position_refs(verified, original, g)
        location = _location_problems(verified, g)
        if location:
            g = _clear(g, location)
        accepted.append((raw, g, ref_cleared + cleared + untraced + location, dropped))

    # pass 2: tap drills into their thread, facts linked in the verified data, build, enrich
    accepted, merged = _merge_tap_drills(verified, accepted)
    cite_count: dict[str, int] = {}
    for _, g, _, _ in accepted:
        for ref in set(g.source_refs):
            cite_count[ref] = cite_count.get(ref, 0) + 1
    kept: list[Feature] = []
    for raw, g, cleared, dropped in accepted:
        linked = [
            r for r in enrich.links(verified, g.source_refs, cite_count) if r not in g.position_refs
        ]
        if linked:
            g = g.model_copy(update={"source_refs": [*g.source_refs, *linked]})
        g, off_type = _drop_params_not_of_type(g)
        problems: list[str] = []
        try:
            feature = _to_feature(g, f"F{len(kept) + 1}", verified, original, problems)
        except ValidationError as exc:
            invalid = _clearable(g, exc)
            feature = None
            if invalid:
                g = _clear(g, invalid)
                problems = []
                try:
                    feature = _to_feature(g, f"F{len(kept) + 1}", verified, original, problems)
                    cleared = [*cleared, *invalid]
                except ValidationError as again:
                    exc = again
            if feature is None:
                rejected.append(
                    RejectedFeature(feature=_as_dict(raw), reasons=_validation_reasons(exc))
                )
                continue
        label = f"{feature.id} ({feature.type})"
        notes += [
            f"{label}: {p} - left out of its tolerances / surface finishes; the fact stays in "
            "its source refs. Check it."
            for p in problems
        ]
        notes += [
            f"{label}: {c.what} cleared and confidence set to low - {c.problem} "
            f"(it was: {c.was}). {c.ask}"
            for c in cleared
        ]
        if dropped:
            notes.append(
                f"{label}: position refs not in the verified data dropped: {', '.join(dropped)}."
            )
        if id(raw) in listed_twice:
            notes.append(
                f"{label}: source refs listed twice, kept once: {', '.join(listed_twice[id(raw)])}."
            )
        if linked:
            notes.append(
                f"{label}: attached {', '.join(linked)} - linked to this feature's facts in the "
                "verified data."
            )
        if off_type:
            allowed = ", ".join(REQUIRED_PARAMS[feature.type] + OPTIONAL_PARAMS[feature.type])
            notes.append(
                f"{label}: {', '.join(off_type)} dropped - not a param of {feature.type} (its "
                f"params: {allowed}). The value stays in the feature's source facts."
            )
        for drill in merged.get(id(raw), []):
            notes.append(
                f"{label}: the HOLE {drill} in the same callout is its tap drill - not a feature "
                "of its own; its facts are kept as this feature's source refs (the tooling has "
                "no tap-drill param)."
            )
        feature = enrich.fill_depth(feature, verified, notes, contradicted_numbers)
        feature = enrich.fill_counterbore(feature, verified, notes, contradicted_numbers)
        feature = enrich.quantity(feature, verified, notes)
        feature = enrich.check_face(feature, notes, projection)
        kept.append(feature)

    bbox = _bounding_box(output.get("bounding_box"), verified, notes)
    kept = enrich.check_turned_types(kept, bbox, notes)
    kept = place_from_spans(kept, original, verified, notes)
    kept = enrich.check_geometry(kept, bbox, notes)
    material = resolve_material(original, aliases, notes)
    if material.material_code is None and not material.candidates:
        notes.append(
            "Material not matched to the tooling materials list"
            + (f" ({material.raw_text})" if material.raw_text else "")
            + "; choose it before confirming."
        )

    if facts.is_inch_drawing(original):
        notes.append(
            "Inch drawing: dimensions, tolerances, thread depths and GD&T values were converted "
            "to mm. Numbers taken from notes or other text are as written - check them."
        )

    part = PartFeatures(material=material, bounding_box=bbox, features=kept)
    used = part.used_refs()
    part.unassigned_facts = [r for r in facts.all_refs(verified) if r not in used]
    required = facts.required_refs(original)
    part.unassigned_required = [r for r in part.unassigned_facts if r in required]
    part.recesses = recesses(part)
    for r in rejected:
        logger.warning(
            "Part-model feature rejected",
            extra={
                "feature_type": r.feature.get("type"),
                "reasons": r.reasons,
            },
        )
    return StructuringResult(part=part, rejected_features=rejected, notes=notes)


def _as_dict(raw: Any) -> dict[str, Any]:
    return raw if isinstance(raw, dict) else {"value": raw}


def _bounding_box(raw: Any, verified: dict, notes: list[str]) -> BoundingBox | None:
    if raw is None:
        notes.append(
            "The overall size of the part was not found in the verified facts; "
            "enter the bounding box before confirming."
        )
        return None
    try:
        g = GeminiBoundingBox.model_validate(raw)
        problems = _ref_problems(verified, g.source_refs)
        if not problems:
            allowed = facts.numbers_of(verified, g.source_refs)
            problems = _untraceable(
                "bounding_box", {facts.number_key(v) for v in (g.x, g.y, g.z)}, allowed
            )
        if not problems:
            return _upper_limits(
                BoundingBox(x=g.x, y=g.y, z=g.z, source_refs=g.source_refs), verified, notes
            )
    except ValidationError as exc:
        problems = _validation_reasons(exc)
    logger.warning("Part-model bounding box rejected", extra={"reasons": problems})
    notes.append(f"Bounding box left out ({'; '.join(problems)}); enter it before confirming.")
    return None


def _upper_size(mm: dict, tol_ref: str, nominal: float | None) -> float | None:
    """The largest size a tolerance allows (mm): 'limits' -> the upper size, unless the
    numbers are deviations (under DEVIATION_SHARE of the nominal, as the confirm gate reads
    them); 'plus_minus' -> nominal + the plus deviation. A fit code or a general tolerance
    gives none."""
    t = facts.fact_at(mm, tol_ref) or {}
    values = [v for v in (t.get("upper"), t.get("lower")) if isinstance(v, int | float)]
    if not values:
        return None
    deviations = t.get("tol_type") == "plus_minus" or (
        t.get("tol_type") == "limits"
        and nominal is not None
        and (min(values) <= 0 or max(values) < DEVIATION_SHARE * nominal)
    )
    if deviations:
        return nominal + max(0.0, *values) if nominal is not None else None
    return max(values) if t.get("tol_type") == "limits" else None


def _upper_limits(bbox: BoundingBox, mm: dict, notes: list[str]) -> BoundingBox:
    """Each side of the box at the largest size its tolerance allows: the stock must hold the
    largest part the drawing accepts (8.54-8.56 -> 8.56). A side's tolerance is one linked
    (dimension_ref) to a cited dimension of that value, or a cited 'limits' tolerance with
    that value as a limit. The tolerance's ref is added to the box's source_refs."""
    linked = facts.links(mm)
    update: dict = {}
    refs = list(bbox.source_refs)
    for axis in ("x", "y", "z"):
        value = getattr(bbox, axis)
        key = facts.number_key(value)
        found: list[tuple[float, str, str]] = []  # (upper, dimension or tolerance, tolerance)
        for ref in bbox.source_refs:
            fact = facts.fact_at(mm, ref) or {}
            if ref.startswith("dimensions[") and facts.number_key(fact.get("value") or 0) == key:
                for t in linked.get(ref, []):
                    if t.startswith("tolerances["):
                        up = _upper_size(mm, t, value)
                        if up is not None:
                            found.append((up, ref, t))
            elif ref.startswith("tolerances[") and fact.get("tol_type") == "limits":
                limits = [v for v in (fact.get("upper"), fact.get("lower")) if v is not None]
                if key in {facts.number_key(v) for v in limits}:
                    up = _upper_size(mm, ref, value)
                    if up is not None:
                        found.append((up, ref, ref))
        if not found:
            continue
        # the largest; named by its dimension when one is cited
        upper, ref, tol = max(found, key=lambda u: (u[0], u[1].startswith("dimensions[")))
        if upper > value + 1e-9:
            update[axis] = round(upper, 4)
            refs += [tol] if tol not in refs else []
            text = str((facts.fact_at(mm, ref) or {}).get("raw_text") or "")[:60]
            notes.append(
                f"Bounding box {axis}: {value:g} -> {update[axis]:g} mm, the upper limit of "
                f"{ref} ({text!r}"
                + (f", {tol}" if tol != ref else "")
                + "): the stock must hold the largest part the tolerance allows."
            )
    return bbox.model_copy(update=update | {"source_refs": refs}) if update else bbox


# ── the Gemini call ──────────────────────────────────────────────────────────
Generate = Callable[..., Awaitable[tuple[Any, str]]]


def structuring_model() -> str:
    return settings.PART_MODEL_GEMINI_MODEL or settings.GEMINI_MODEL


async def generate_with_model(
    contents: list,
    *,
    deadline: float,
    system_prompt: str,
    schema: type,
    purpose: str,
    model: str | None = None,
):
    """Module 1's generate() with a chosen model (PART_MODEL_GEMINI_MODEL) and temperature 0:
    same retries, same fallback to GEMINI_FALLBACK_MODEL after a 503, same usage log and
    errors. Module 1's generate() always uses GEMINI_MODEL and is not changed by this module."""
    model = model or structuring_model()
    try:
        try:
            response = await gemini_extractor._generate_with_retries(
                model, contents, deadline, system_prompt, schema, temperature=TEMPERATURE
            )
        except genai_errors.APIError as exc:
            fallback = settings.GEMINI_FALLBACK_MODEL
            if exc.code != 503 or not fallback or fallback == model:
                raise
            logger.warning(
                "Part-model model overloaded after retries, using fallback model",
                extra={"model": model, "fallback_model": fallback},
            )
            model = fallback
            response = await gemini_extractor._generate_with_retries(
                model, contents, deadline, system_prompt, schema, temperature=TEMPERATURE
            )
    # every failure carries what kind it was (failures.py), for the error log
    except genai_errors.APIError as exc:
        raise GenerationFailed(
            f"Gemini API error {exc.code} ({model}): {exc.message}", classify(exc, model)
        ) from exc
    except ModelError as exc:  # Module 1's helper: the time budget used up
        raise GenerationFailed(str(exc), classify(exc, model)) from exc
    except Exception as exc:  # network errors, client timeouts
        raise GenerationFailed(
            f"Gemini request failed ({model}): {type(exc).__name__}: {exc}", classify(exc, model)
        ) from exc
    gemini_extractor._log_usage(model, response, purpose)
    if not response.text:
        reason = response.candidates[0].finish_reason if response.candidates else None
        raise failed(
            f"Gemini returned an empty response ({model}, finish_reason={reason})",
            "empty_response",
            model,
        )
    return response, model


async def structure_features(
    verified: dict,
    file_contents: list,
    aliases: "MaterialLookup | Mapping[str, str]",
    *,
    generate: Generate | None = None,
) -> StructuringResult:
    """One Gemini call + the checks. Raises ModelError (nothing to store) when Gemini fails
    or answers with something that is not JSON in the expected shape."""
    generate = generate or generate_with_model
    response, model = await generate(
        build_contents(file_contents, verified),
        deadline=time.monotonic() + settings.PART_MODEL_TIMEOUT_S,
        system_prompt=load_system_prompt(),
        schema=GeminiPartModel,
        purpose="part_model",
    )
    try:
        output = json.loads(response.text)
    except (TypeError, ValueError) as exc:
        raise failed(
            f"Gemini part-model output ({model}) is not JSON: {exc}", "bad_output", model
        ) from exc
    try:
        result = check_output(output, verified, aliases)
    except GenerationFailed:
        raise
    except ModelError as exc:  # JSON, but not in the expected shape
        raise failed(str(exc), "bad_output", model) from exc
    result.model = model
    result.raw_output = response.text
    result.temperature = TEMPERATURE
    logger.info(
        "Part model structured",
        extra={
            "model": model,
            "prompt_version": PROMPT_VERSION,
            "features": len(result.part.features),
            "rejected_features": len(result.rejected_features),
            "unassigned_facts": len(result.part.unassigned_facts),
        },
    )
    return result
