"""
Module 2.5, Step 4: feature structuring. Gemini groups the verified facts of a confirmed
verification snapshot into features; this module checks everything it returns.

    original file + verified facts --Gemini--> features, bounding box
    material: from the verified material section (material.py), not from Gemini

Checks on Gemini's output (a failing feature is NOT stored; it is returned in
`rejected_features` with the reasons, and logged):
- every source_ref exists in the verified facts (spec);
- every number in the feature's params and thread size is one of the numbers of the facts
  it references - so no value is invented;
- the feature is valid against the Feature model (type, face, ranges...).
A feature's tolerances and surface finishes are not written by Gemini: they are built here
from the tolerance / finish facts it references, numbers in mm (µm for roughness) and the
drawing's text kept with its unit (`text_unit`), so no number has an unclear unit.
The bounding box gets the same checks; if it fails it is left out (a note says why) and
the confirm gate asks the user for it.

`unassigned_facts` is computed, not taken from Gemini: every verified fact that is not used
by the material, the bounding box or a kept feature. So nothing silently disappears.

A location note or an axial position with a number that is not in the facts (e.g. the
drawing's inch text "2.75 [69.9]" in a note) does not reject the feature: that field is
cleared, the feature's confidence is set to low and the generation notes say why. A cleared
axial position is then asked for by the confirm gate (AXIAL_POSITION_MISSING on a turned
feature; on a round part a hole/chamfer needs a face or an axial position).

Gemini's answer is kept exactly as returned (`raw_output`, the response text, before any
check) so a feature can be traced back to what Gemini said. Gemini is called at temperature 0.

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
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.part_model import (
    FEATURE_TYPE_NAMES,
    FEATURE_TYPES,
    OPTIONAL_PARAMS,
    PARAM_NAMES,
    REQUIRED_PARAMS,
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
from app.services.extraction import gemini_extractor
from app.services.extraction.errors import ModelError
from app.services.part_model import facts
from app.services.part_model.material import resolve_material

logger = get_logger(__name__)

PROMPT_VERSION = "part-model-structure-v2"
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


class GeminiFeature(_Loose):
    type: FeatureType
    params: GeminiParams
    face: Face
    axial_position: GeminiAxialPosition | None = None
    location_note: str | None = None
    source_refs: list[str]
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
        lines.append(f"- {t} ({FEATURE_TYPE_NAMES[t]}): required {required}; optional {optional}")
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
    return [*file_contents, f"VERIFIED FACTS:\n{listing}", TASK_INSTRUCTION]


# ── checking Gemini's answer ─────────────────────────────────────────────────
def _ref_problems(verified: dict, refs: list) -> list[str]:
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


def _untraceable(what: str, values: set[float], allowed: set[float]) -> list[str]:
    missing = sorted(values - allowed)
    return (
        [f"{what}: {', '.join(f'{v:g}' for v in missing)} not in its source facts"]
        if missing
        else []
    )


def _value_problems(verified: dict, original: dict, g: GeminiFeature) -> list[str]:
    """Numbers in params must be numbers of the facts in mm.
    A thread size is a designation as written (3/8-16 UNC), so the original numbers count.
    The location note and the axial position are checked separately (_location_problems):
    they never reject the feature."""
    allowed = facts.numbers_of(verified, g.source_refs)
    as_written = allowed | facts.numbers_of(original, g.source_refs)
    problems = []
    for name in _NUMERIC_PARAMS:
        value = getattr(g.params, name)
        if value is not None:
            problems += _untraceable(f"params.{name}", {facts.number_key(value)}, allowed)
    for name in _TEXT_PARAMS:
        problems += _untraceable(
            f"params.{name}", facts.numbers_in_text(getattr(g.params, name)), as_written
        )
    return problems


@dataclass
class _Cleared:
    field: str  # GeminiFeature field that is cleared
    what: str  # for the note: "location note", "axial position"
    problem: str
    was: str  # the cleared value, as text
    ask: str  # what the user should do


def _location_problems(verified: dict, g: GeminiFeature) -> list[_Cleared]:
    """Numbers in the location note and the axial position must be numbers of the facts in
    mm. What fails is cleared (not rejected)."""
    allowed = facts.numbers_of(verified, g.source_refs)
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


def _tolerances(refs: list[str], mm: dict, original: dict) -> list[FeatureTolerance]:
    """From the referenced tolerance facts: numbers in mm, the text as written + its unit."""
    out = []
    for ref in refs:
        if not ref.startswith("tolerances["):
            continue
        fact, raw = facts.fact_at(mm, ref), facts.fact_at(original, ref)
        out.append(
            FeatureTolerance(
                source_ref=ref,
                tol_type=fact.get("tol_type"),
                fit_code=fact.get("fit_code"),
                upper_mm=fact.get("upper"),
                lower_mm=fact.get("lower"),
                text=(raw.get("raw_text") or None) and raw["raw_text"][:200],
                text_unit="inch" if fact.get("converted_from") == "inch" else "mm",
            )
        )
    return out


def _finishes(refs: list[str], mm: dict, original: dict) -> list[FeatureFinish]:
    out = []
    for ref in refs:
        if not ref.startswith("surface_finish["):
            continue
        fact, raw = facts.fact_at(mm, ref), facts.fact_at(original, ref)
        parameter = fact.get("parameter")
        value = fact.get("value") or None
        out.append(
            FeatureFinish(
                source_ref=ref,
                parameter=parameter,
                value=value,
                unit="um" if value is not None and parameter in ("Ra", "Rz") else None,
                text=(raw.get("raw_text") or None) and raw["raw_text"][:200],
                text_unit=raw.get("unit"),
            )
        )
    return out


def _to_feature(g: GeminiFeature, feature_id: str, mm: dict, original: dict) -> Feature:
    return Feature(
        id=feature_id,
        type=g.type,
        params=g.params.model_dump(exclude_none=True),
        tolerances=_tolerances(g.source_refs, mm, original),
        surface_finishes=_finishes(g.source_refs, mm, original),
        location={
            "face": g.face,
            "note": (g.location_note or "")[:200],
            "axial_position": g.axial_position.model_dump() if g.axial_position else None,
        },
        source_refs=g.source_refs,
        confidence=g.confidence,
    )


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


def check_output(output: Any, verified: dict, aliases: Mapping[str, str]) -> StructuringResult:
    """Turn Gemini's parsed JSON into a part model; reject what cannot be traced."""
    if not isinstance(output, dict) or not isinstance(output.get("features", []), list):
        raise ModelError("Gemini part-model output is not an object with a features list")
    original, verified = verified, facts.in_mm(verified)  # values are checked in mm

    rejected: list[RejectedFeature] = []
    kept: list[Feature] = []
    notes: list[str] = []
    for raw in output.get("features") or []:
        try:
            g = GeminiFeature.model_validate(raw)
        except ValidationError as exc:
            rejected.append(
                RejectedFeature(feature=_as_dict(raw), reasons=_validation_reasons(exc))
            )
            continue
        reasons = _ref_problems(verified, g.source_refs)
        if not reasons:
            reasons = _value_problems(verified, original, g)
        if not reasons:
            cleared = _location_problems(verified, g)
            if cleared:
                g = g.model_copy(update={c.field: None for c in cleared} | {"confidence": "low"})
            try:
                feature = _to_feature(g, f"F{len(kept) + 1}", verified, original)
                kept.append(feature)
                notes += [
                    f"{feature.id} ({feature.type}): {c.what} cleared and confidence set to "
                    f"low - {c.problem} (it was: {c.was}). {c.ask}"
                    for c in cleared
                ]
                continue
            except ValidationError as exc:
                reasons = _validation_reasons(exc)
        rejected.append(RejectedFeature(feature=_as_dict(raw), reasons=reasons))

    bbox = _bounding_box(output.get("bounding_box"), verified, notes)
    material = resolve_material(original, aliases)
    if material.material_code is None:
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

    used = (
        set(material.source_refs)
        | set(bbox.source_refs if bbox else [])
        | {r for f in kept for r in f.source_refs}
    )
    unassigned = [r for r in facts.all_refs(verified) if r not in used]
    part = PartFeatures(
        material=material, bounding_box=bbox, features=kept, unassigned_facts=unassigned
    )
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
            return BoundingBox(x=g.x, y=g.y, z=g.z, source_refs=g.source_refs)
    except ValidationError as exc:
        problems = _validation_reasons(exc)
    logger.warning("Part-model bounding box rejected", extra={"reasons": problems})
    notes.append(f"Bounding box left out ({'; '.join(problems)}); enter it before confirming.")
    return None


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
    except genai_errors.APIError as exc:
        raise ModelError(f"Gemini API error {exc.code} ({model}): {exc.message}") from exc
    except ModelError:
        raise
    except Exception as exc:  # network errors, client timeouts
        raise ModelError(f"Gemini request failed ({model}): {type(exc).__name__}: {exc}") from exc
    gemini_extractor._log_usage(model, response, purpose)
    if not response.text:
        reason = response.candidates[0].finish_reason if response.candidates else None
        raise ModelError(f"Gemini returned an empty response ({model}, finish_reason={reason})")
    return response, model


async def structure_features(
    verified: dict,
    file_contents: list,
    aliases: Mapping[str, str],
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
        raise ModelError(f"Gemini part-model output ({model}) is not JSON: {exc}") from exc
    result = check_output(output, verified, aliases)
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
