"""
Module 2.5: what the code adds to a checked feature from the verified facts it cites -
deterministic, never from Gemini. Each change is recorded as a generation note.

- links():     facts the verified data links to a feature (feature_ref to the Module 1 feature
               the part-model feature cites; dimension_ref to a dimension it cites) belong to it.
- fill_depth(): a feature that cites a depth fact (dimension dim_type "depth", or a thread's
               depth for a threaded hole) but has no depth param gets that depth. Several
               different depths cited -> nothing is filled, the user is asked.
- quantity():  the count of the verified Module 1 feature it cites (4X -> 4).
- check_face(): the face must be backed by the drawing view it was read from: no named view
               -> confidence at most medium; a view that shows another face -> confidence low.
- check_turned_types(): an internal turned type (ID_BORE, ...) on a part with no outside
               turned feature and a box with no round section is probably a milled hole:
               confidence low and a note; the type is not changed.
"""

import itertools
import re
from collections.abc import Iterable

from app.schemas.part_model import (
    OPTIONAL_PARAMS,
    REQUIRED_PARAMS,
    ROTATIONAL_TYPES,
    BoundingBox,
    Feature,
)
from app.services.part_model import facts

_THREAD_DEPTH_TYPES = ("THREADED_HOLE", "THREAD_ID")
# turned types made inside the part; a milled part can only have these by mistake
_INTERNAL_TURNED = frozenset({"ID_BORE", "AXIAL_HOLE", "GROOVE_ID", "THREAD_ID"})
_MILLED_ALTERNATIVE = {"ID_BORE": "HOLE", "AXIAL_HOLE": "HOLE", "THREAD_ID": "THREADED_HOLE"}
_ROUND_SECTION = 0.01  # two box sides within 1 % are a diameter
_VIEW_WORDS = (
    ("TOP", "top"),
    ("PLAN", "top"),
    ("BOTTOM", "bottom"),
    ("FRONT", "front"),
    ("REAR", "back"),
    ("BACK", "back"),
    ("LEFT", "left"),
    ("RIGHT", "right"),
)


def _label(f: Feature) -> str:
    return f"{f.id} ({f.type})"


# ── links in the verified data ───────────────────────────────────────────────
def links(verified: dict, cited: Iterable[str], cite_count: dict[str, int]) -> list[str]:
    """Facts linked (feature_ref / dimension_ref) to a fact this feature cites - only when no
    other feature cites that fact, so a link is never split between two features."""
    linked = facts.links(verified)
    out: list[str] = []
    queue = [r for r in cited if cite_count.get(r, 0) == 1]
    seen = set(cited)
    while queue:
        target = queue.pop(0)
        for ref in linked.get(target, []):
            if ref not in seen:
                seen.add(ref)
                out.append(ref)
                queue.append(ref)  # a tolerance of a linked dimension belongs too
    return out


# ── depth ────────────────────────────────────────────────────────────────────
def _depth_candidates(f: Feature, mm: dict) -> list[tuple[float, str, str]]:
    def text(fact: dict) -> str:
        return str(fact.get("raw_text") or "")[:60]

    found: list[tuple[float, str, str]] = []
    if f.type in _THREAD_DEPTH_TYPES:
        for ref in f.source_refs:
            fact = facts.fact_at(mm, ref) if ref.startswith("threads[") else None
            if fact and isinstance(fact.get("depth"), int | float) and fact["depth"] > 0:
                found.append((float(fact["depth"]), ref, text(fact)))
    if not found:
        for ref in f.source_refs:
            fact = facts.fact_at(mm, ref) if ref.startswith("dimensions[") else None
            if (
                fact
                and fact.get("dim_type") == "depth"
                and isinstance(fact.get("value"), int | float)
            ):
                found.append((float(fact["value"]), ref, text(fact)))
    return found


def fill_depth(f: Feature, mm: dict, notes: list[str]) -> Feature:
    if (
        f.params.depth is not None
        or "depth" not in REQUIRED_PARAMS[f.type] + OPTIONAL_PARAMS[f.type]
    ):
        return f
    found = _depth_candidates(f, mm)
    values = sorted({facts.number_key(v) for v, _, _ in found})
    if len(values) == 1 and values[0] > 0:
        value, ref, text = found[0]
        notes.append(
            f"{_label(f)}: depth {value:g} filled from {ref} ({text!r}), a depth fact the feature "
            "cites but Gemini did not use."
        )
        return f.model_copy(update={"params": f.params.model_copy(update={"depth": value})})
    if len(values) > 1:
        notes.append(
            f"{_label(f)}: several depths cited ({', '.join(f'{v:g}' for v in values)}); depth "
            "not filled - enter it."
        )
    return f


# ── quantity ─────────────────────────────────────────────────────────────────
def quantity(f: Feature, mm: dict, notes: list[str]) -> Feature:
    counts = set()
    for ref in f.source_refs:
        fact = facts.fact_at(mm, ref) if ref.startswith("features[") else None
        count = fact.get("count") if fact else None
        if isinstance(count, int) and not isinstance(count, bool) and count >= 1:
            counts.add(count)
    if len(counts) == 1:
        return f.model_copy(update={"quantity": counts.pop()})
    if len(counts) > 1:
        notes.append(
            f"{_label(f)}: it cites features with different counts ({', '.join(map(str, sorted(counts)))}); "
            "quantity left at 1 - check it."
        )
    return f


# ── face ─────────────────────────────────────────────────────────────────────
def view_face(view: str | None) -> str | None:
    """The face a named view looks at ('FRONT VIEW' -> front); None if not clear."""
    text = (view or "").upper()
    hits = {face for word, face in _VIEW_WORDS if re.search(rf"\b{word}\b", text)}
    return hits.pop() if len(hits) == 1 else None


def check_face(f: Feature, notes: list[str]) -> Feature:
    face, view = f.location.face, f.location.view
    if f.type in ROTATIONAL_TYPES or face == "unknown":
        return f
    seen_from = view_face(view)
    if seen_from is None:
        if f.confidence == "high":
            notes.append(
                f"{_label(f)}: confidence lowered to medium - face {face!r} is not tied to a named "
                f"drawing view ({'view: ' + repr(view) if view else 'no view given'}). Check the face."
            )
            return f.model_copy(update={"confidence": "medium"})
        return f
    if seen_from != face:
        notes.append(
            f"{_label(f)}: face {face!r} does not match the view it was read from ({view} -> "
            f"{seen_from}); confidence set to low. Check the face."
        )
        return f.model_copy(update={"confidence": "low"})
    return f


# ── turned types on a milled part ────────────────────────────────────────────
def _round_section(bbox: BoundingBox) -> bool:
    if bbox.turning_axis is not None:
        return True
    sides = sorted((bbox.x, bbox.y, bbox.z))
    return any(b - a <= _ROUND_SECTION * b for a, b in itertools.pairwise(sides))


def check_turned_types(
    features: list[Feature], bbox: BoundingBox | None, notes: list[str]
) -> list[Feature]:
    """An internal turned type (ID_BORE...) makes the part 'round' for the stock suggestion
    and the confirm gate. On a part with no outside turned feature and a box with no round
    section (80 x 50 x 30 block) it is almost always a milled hole: flagged, not retyped."""
    if bbox is None or _round_section(bbox):
        return features
    if any(f.type in ROTATIONAL_TYPES - _INTERNAL_TURNED for f in features):
        return features
    out = []
    for f in features:
        if f.type in _INTERNAL_TURNED:
            instead = _MILLED_ALTERNATIVE.get(f.type)
            notes.append(
                f"{_label(f)}: a turned type, but the part has no outside turned feature and its "
                f"box ({bbox.x:g} x {bbox.y:g} x {bbox.z:g}) has no round section - the part "
                "looks milled; confidence set to low."
                + (f" If it is milled, change the type to {instead}." if instead else "")
            )
            f = f.model_copy(update={"confidence": "low"})
        out.append(f)
    return out
