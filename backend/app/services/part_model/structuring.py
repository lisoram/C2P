"""
Module 2.5, Step 4: feature structuring. Gemini groups the verified facts of a confirmed
verification snapshot into features; this module checks everything it returns.

    original file + verified facts --Gemini--> features, bounding box
    material: from the verified material section (material.py), not from Gemini

Checks on Gemini's output (a failing feature is NOT stored; it is returned in
`rejected_features` with the reasons, and logged):
- every source_ref exists in the verified facts (spec);
- every number in the feature (params, tolerance, surface_finish, location note) is one of
  the numbers of the facts it references - so no value is invented;
- the feature is valid against the Feature model (type, face, ranges...).
The bounding box gets the same checks; if it fails it is left out (a note says why) and
the confirm gate asks the user for it.

`unassigned_facts` is computed, not taken from Gemini: every verified fact that is not used
by the material, the bounding box or a kept feature. So nothing silently disappears.

Feature ids are given here (F1, F2, ... in Gemini's order, kept features only).
"""

import json
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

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
    FeatureType,
    PartFeatures,
    RejectedFeature,
)
from app.services.extraction import gemini_extractor
from app.services.extraction.errors import ModelError
from app.services.part_model import facts
from app.services.part_model.material import resolve_material

logger = get_logger(__name__)

PROMPT_VERSION = "part-model-structure-v1"
PROMPT_PATH = Path(__file__).parent / "prompts" / "structure_features.md"
GENERATED_BY = "gemini"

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


class GeminiFeature(_Loose):
    type: FeatureType
    params: GeminiParams
    tolerance: str | None = None
    surface_finish: str | None = None
    face: Face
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
    """Numeric params must be numbers of the facts in mm. Texts (tolerance, finish, thread
    size, note) are as written on the drawing, so the original numbers count for them too."""
    allowed = facts.numbers_of(verified, g.source_refs)
    allowed_in_text = allowed | facts.numbers_of(original, g.source_refs)
    problems = []
    for name in _NUMERIC_PARAMS:
        value = getattr(g.params, name)
        if value is not None:
            problems += _untraceable(f"params.{name}", {facts.number_key(value)}, allowed)
    for name in _TEXT_PARAMS:
        problems += _untraceable(
            f"params.{name}", facts.numbers_in_text(getattr(g.params, name)), allowed_in_text
        )
    for name in ("tolerance", "surface_finish", "location_note"):
        problems += _untraceable(name, facts.numbers_in_text(getattr(g, name)), allowed_in_text)
    return problems


def _to_feature(g: GeminiFeature, feature_id: str) -> Feature:
    return Feature(
        id=feature_id,
        type=g.type,
        params=g.params.model_dump(exclude_none=True),
        tolerance=g.tolerance or None,
        surface_finish=g.surface_finish or None,
        location={"face": g.face, "note": (g.location_note or "")[:200]},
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


def check_output(output: Any, verified: dict, aliases: Mapping[str, str]) -> StructuringResult:
    """Turn Gemini's parsed JSON into a part model; reject what cannot be traced."""
    if not isinstance(output, dict) or not isinstance(output.get("features", []), list):
        raise ModelError("Gemini part-model output is not an object with a features list")
    original, verified = verified, facts.in_mm(verified)  # values are checked in mm

    rejected: list[RejectedFeature] = []
    kept: list[Feature] = []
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
            try:
                kept.append(_to_feature(g, f"F{len(kept) + 1}"))
                continue
            except ValidationError as exc:
                reasons = _validation_reasons(exc)
        rejected.append(RejectedFeature(feature=_as_dict(raw), reasons=reasons))

    notes: list[str] = []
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


async def structure_features(
    verified: dict,
    file_contents: list,
    aliases: Mapping[str, str],
    *,
    generate: Generate | None = None,
) -> StructuringResult:
    """One Gemini call + the checks. Raises ModelError (nothing to store) when Gemini fails
    or answers with something that is not JSON in the expected shape."""
    generate = generate or gemini_extractor.generate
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
