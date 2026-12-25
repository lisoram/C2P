"""
Module 4, Phase C: the plan's setups and step order, numbered 10, 20, 30... Pure functions.

Order (agreed 22 Dec 2026; source in brackets):
- O1 within a feature, the rule's step order (rule_operations.seq) is kept [database];
- O2 turning setups first, then milling [spec 3], with a "please review" warning;
- O3 steps outsourced by default (HONE, GRIND_*, GUN_DRILL) last, in one `external` setup
  [proposal]; a step whose tool is not owned (status outsource) stays in its setup;
- O4 within a setup by stage (STAGE below) [proposal];
- O5 within a stage: the same tool (and holder) together, then the part model's feature
  order, then the rule order [proposal].
O1 always wins: the order inside a setup is a topological sort with O4 / O5 as tie-breaks.

Setups, from what the part model has (D1, D2):
- turning: a turned feature goes to the end its span's centre is nearer (span from the axial
  position, its extent and the part length); a through or full-length feature, or one with no
  axial position, goes to the first turning setup and needs review; the left end as drawn is
  first, with a warning that the data does not say which end is clamped first;
- milling: one setup per face (3-axis: one face per clamping), in the order top, bottom,
  front, back, left, right, then "face not known" (needs review);
- a "both" step (spot drill, ream, tap...) goes with its feature: turning for a rotational
  feature, else as the feature's other steps (milling when all are "both");
- C1 (agreed 23 Dec 2026, K3a): an edge chamfer (CHAMFER_EDGE, now "both") on a turned part
  whose face is not known goes to turning: the end of its axial position, or with none the
  first turning setup ("no axial position" review). A chamfer with a known face is milled.
  A chamfer placed in a turning setup needs review: the data does not say whether the edge
  is outside or inside a bore (OUTSIDE_EDGE).
- Wording (23 Dec 2026): plain texts; "face not known" and "on a round part" are one fact of
  the feature (where it is), so they are one review item.
- Where a feature is (24 Dec 2026, for Phase D's warning on a step moved to a setup of another
  face or end): `feature_places` gives, per setup kind the feature was planned in, the end or
  face it was placed by, as above; None when it was placed for want of one (either end, no
  axial position, face not known). `setup_place` reads a setup's end or face from its label.
"""

from collections.abc import Iterable

from app.schemas.part_model import ROTATIONAL_TYPES, BoundingBox, Feature, PartFeatures, Stock
from app.schemas.process_plan import (
    FeatureOperations,
    OperationsResult,
    PlannedOperation,
    ReviewFinding,
    Setup,
)
from app.services.part_model.stock import round_axes, turning_axis
from app.services.process_plan.operations import MANUAL_REVIEW
from app.services.process_plan.wording import compose, findings_of, joined

STEP_GAP = 10
STAGE: dict[str, int] = {
    **dict.fromkeys(("FACE_MILL", "TURN_FACE"), 10),
    **dict.fromkeys(
        ("POCKET_ROUGH", "SLOT_MILL", "CONTOUR_ROUGH", "BORE_ROUGH", "SHOULDER_MILL",
         "TURN_OD_ROUGH"),
        20,
    ),
    **dict.fromkeys(("SPOT_DRILL", "CENTRE_DRILL"), 30),
    **dict.fromkeys(
        ("DRILL", "DRILL_DEEP", "DRILL_INDEXABLE", "DRILL_LATHE", "HELICAL_INTERPOLATE"), 40
    ),
    "TURN_ID_ROUGH": 45,
    **dict.fromkeys(
        ("POCKET_FINISH", "SLOT_FINISH", "CONTOUR_FINISH", "SURFACE_3D_FINISH", "BORE_FINISH",
         "TURN_OD_FINISH", "TURN_ID_FINISH"),
        50,
    ),
    **dict.fromkeys(
        ("REAM", "COUNTERBORE", "COUNTERSINK", "TAP", "TAP_FORM", "THREAD_MILL", "GROOVE_OD",
         "GROOVE_ID", "THREAD_TURN_OD", "THREAD_TURN_ID"),
        60,
    ),
    "CHAMFER_EDGE": 70,
    "PART_OFF": 80,
}  # fmt: skip
UNKNOWN_STAGE = 55  # an operation not in the table: between finishing and hole finishing
FACE_ORDER = ("top", "bottom", "front", "back", "left", "right", "unknown")
# the param that gives a turned feature's extent along the axis (as Module 2.5's
# axis.EXTENT_PARAM; an external thread's is its length - it was read from depth, which that
# type does not have)
EXTENT = {
    "OD_CYLINDER": "length",
    "OD_PROFILE": "length",
    "ID_BORE": "depth",
    "AXIAL_HOLE": "depth",
    "THREAD_OD": "length",
    "THREAD_ID": "depth",
    "GROOVE_OD": "width",
    "GROOVE_ID": "width",
}
FULL_LENGTH_MM = 0.5  # a span within 0.5 mm of both ends counts as full length
LATHE_PREDRILLS = frozenset({"DRILL_LATHE"})

EITHER_END = (
    "This can be turned from either end (it goes through or runs the full length), so it is "
    "placed in the first turning setup. A full-length diameter cannot be turned in one clamping."
)
NO_POSITION = (
    "Its position along the part is not known, so the end it is turned from is not known. It is "
    "placed in the first turning setup. Check the drawing."
)
NO_LENGTH = (
    "The part length is not known, so it is turned from the end it is dimensioned from. Check "
    "the drawing."
)
NO_FACE = "The face it is on is not known, so its setup is not known. Check the drawing."
ROUND_PART_FACE = (
    "Where this is on the round part is not known: on the diameter (radial) or in an end face, "
    "and at what angle. So its setup is not known. Check the drawing."
)
OUTSIDE_EDGE = (
    "Assumed to be on an outside edge; if it is inside a bore, the external holder will not "
    "reach it."
)
UNKNOWN_FACE_SETUP = "Face not known. Check where these features are and how the part is clamped."
NOT_IN_RULE_ORDER = "Its steps are not in the method's order across the setups. Check the order."
TURN_AND_MILL = (
    "The part needs turning and milling: turning setups are planned first, then milling. "
    "Please review."
)
WHICH_END = "Which end of the part is clamped first is not in the data: the left end as drawn is planned first."
MILL_ORDER = (
    "Milling setup order and datum faces are not in the data: check the order of the setups."
)


def end_label(end: str) -> str:
    return f"{end} end (as drawn)"


def face_label(face: str) -> str:
    return "face not known" if face == "unknown" else f"{face} face"


_PLACES = {
    "turning": {end_label(e): e for e in ("left", "right")},
    "milling": {face_label(f): f for f in FACE_ORDER if f != "unknown"},
}


def setup_place(setup: Setup) -> str | None:
    """The end ('left' / 'right') or face ('top'...) a turning or milling setup is for; None
    for 'face not known' and the other setups."""
    return _PLACES.get(setup.kind, {}).get(setup.label)


def part_length(bbox: BoundingBox | None) -> float | None:
    if bbox is None or turning_axis(bbox) is None:
        return None
    return round_axes(bbox)[1]


def turned_end(feature: Feature, length: float | None) -> tuple[str | None, str | None]:
    """(end, review reason): 'left' / 'right', or None for the first turning setup."""
    axial = feature.location.axial_position
    if axial is None:
        return None, NO_POSITION
    param = EXTENT.get(feature.type)
    extent = (getattr(feature.params, param) if param else None) or 0.0
    if feature.params.through:
        return None, EITHER_END
    if length is None:
        return axial.from_end, NO_LENGTH
    start = axial.distance_mm if axial.from_end == "left" else length - axial.distance_mm - extent
    stop = start + extent
    if start <= FULL_LENGTH_MM and stop >= length - FULL_LENGTH_MM:
        return None, EITHER_END
    centre = (start + stop) / 2
    if centre == length / 2:
        return None, EITHER_END
    return ("left" if centre < length / 2 else "right"), None


def reach_from_end(feature: Feature, end: str | None, length: float | None) -> float | None:
    """B2 (24 Dec 2026): how far from the face of the end it is turned from a turned feature
    goes (its far end), in mm; None when not known (no end, no axial position or extent, or no
    part length for a feature dimensioned from the other end). Through or full length: the
    part length."""
    if end is None:
        return None
    param = EXTENT.get(feature.type)
    extent = getattr(feature.params, param) if param else None
    if feature.params.through:
        return length
    axial = feature.location.axial_position
    if axial is None or extent is None:
        return None
    if axial.from_end == end:
        return round(axial.distance_mm + extent, 4)
    return round(length - axial.distance_mm, 4) if length is not None else None


# B2 fix (24 Dec 2026): a depth is used only when the part model's position and length of
# the feature can be trusted
COAXIAL_INTERNAL = frozenset({"ID_BORE", "THREAD_ID", "AXIAL_HOLE"})  # one bore of the axis
OVERLAP_MM = 0.05  # bores that meet end to end share a boundary; rounding of inch values
UNKNOWN_DEPTH = "is not known (its position along the part or its depth is missing)"


def axial_span(feature: Feature, length: float | None) -> tuple[float, float] | None:
    """(start, end) of a turned feature along the axis, in mm from the left end as drawn;
    None when its position or extent is not known (or the part length, when it is dimensioned
    from the right end)."""
    param = EXTENT.get(feature.type)
    extent = getattr(feature.params, param) if param else None
    if feature.params.through:
        return (0.0, length) if length is not None else None
    axial = feature.location.axial_position
    if axial is None or extent is None:
        return None
    if axial.from_end == "left":
        return axial.distance_mm, axial.distance_mm + extent
    if length is None:
        return None
    return length - axial.distance_mm - extent, length - axial.distance_mm


def position_doubt(feature: Feature, part: PartFeatures) -> str | None:
    """Why the part model's position or length of a turned feature cannot be trusted, or None:
    it is marked low confidence; it runs past the part; or it lies over another coaxial bore or
    internal thread (two of them cannot fill one stretch of the axis)."""
    if feature.confidence == "low":
        return f"the part model gives {feature.id} low confidence"
    length = part_length(part.bounding_box)
    span = axial_span(feature, length)
    if span is None:
        return None
    a, b = span
    if length is not None and (a < -OVERLAP_MM or b > length + OVERLAP_MM):
        return (
            f"the part model puts {feature.id} at {_mm(a)} to {_mm(b)} mm from the left end, "
            f"past the part's length ({_mm(length)} mm)"
        )
    if feature.type not in COAXIAL_INTERNAL:
        return None
    others = []
    for other in part.features:
        if other.id == feature.id or other.type not in COAXIAL_INTERNAL:
            continue
        o = axial_span(other, length)
        if o is not None and min(b, o[1]) - max(a, o[0]) > OVERLAP_MM:
            others.append(f"{other.id} ({_mm(o[0])} to {_mm(o[1])})")
    if not others:
        return None
    return (
        f"the part model puts {feature.id} ({_mm(a)} to {_mm(b)}) over the same stretch of the "
        f"axis as {joined(others)}, in mm from the left end, which cannot all be right"
    )


def _mm(x: float) -> str:
    return f"{round(x, 2):g}"


def step_reach(
    features: list[Feature], end: str | None, part: PartFeatures
) -> tuple[float | None, str | None]:
    """(how far from the face of `end` a step must reach: the farthest of its features' far
    ends, why it is not used). The why completes "How deep this goes from the left end (as
    drawn) …": "is not known (…)" or "cannot be trusted (…)"; the depth is then None."""
    if end is None:
        return None, None
    length = part_length(part.bounding_box)
    reaches = []
    for f in features:
        if doubt := position_doubt(f, part):
            return None, f"cannot be trusted ({doubt})"
        reach = reach_from_end(f, end, length)
        if reach is None:
            return None, UNKNOWN_DEPTH
        reaches.append(reach)
    return (max(reaches), None) if reaches else (None, UNKNOWN_DEPTH)


def turning_ends(result: OperationsResult, part: PartFeatures) -> dict[str, tuple[str, str | None]]:
    """Feature id -> (the end its turning steps are planned from, the reason it needs review)
    for every feature with turning steps: its own end (turned_end), else (either end, no
    position) the first end that has features, else the left end. Phase C places the steps
    by it; Phase B reads it for the depth a boring bar or a lathe drill must reach."""
    features = {f.id: f for f in part.features}
    length = part_length(part.bounding_box)
    kinds = step_kinds(result, part)
    own: dict[str, tuple[str | None, str | None]] = {}
    for fo in result.features:
        if any(kinds[(fo.feature_id, s.order_in_feature)] == "turning" for s in fo.operations):
            own[fo.feature_id] = turned_end(features[fo.feature_id], length)
    known = [e for e in ("left", "right") if any(end == e for end, _ in own.values())]
    first = known[0] if known else "left"
    return {fid: (end or first, reason) for fid, (end, reason) in own.items()}


def step_kind(
    step: PlannedOperation,
    feature: Feature,
    steps: list[PlannedOperation],
    turned_part: bool = False,
) -> str:
    """turning / milling / external / manual for one step (D4: outsourced -> external).
    turned_part: the part has turning steps (C1: its edge chamfers can be turned)."""
    if step.operation == MANUAL_REVIEW:
        return "manual"
    if step.outsourced_by_default or step.machine_kind == "external":
        return "external"
    if step.machine_kind in ("turning", "milling"):
        return step.machine_kind
    if feature.type in ROTATIONAL_TYPES:
        return "turning"
    if turned_part and feature.type == "CHAMFER_EDGE" and feature.location.face == "unknown":
        return "turning"
    others = {s.machine_kind for s in steps if s.machine_kind in ("turning", "milling")}
    return "turning" if others == {"turning"} else "milling"


def step_kinds(result: OperationsResult, part: PartFeatures) -> dict[tuple[str, int], str]:
    """Every step's kind, (feature id, rule step) -> kind. Phase B uses it to keep only the
    tool types that fit the setup (C1, K4a), Phase C to place the steps."""
    features = {f.id: f for f in part.features}

    def kinds(turned: bool) -> dict[tuple[str, int], str]:
        return {
            (fo.feature_id, s.order_in_feature): step_kind(
                s, features[fo.feature_id], fo.operations, turned
            )
            for fo in result.features
            for s in fo.operations
        }

    first = kinds(False)
    return kinds(True) if "turning" in first.values() else first


def _tool_key(step: PlannedOperation) -> tuple[str, str]:
    return (
        step.tool.tool_code if step.tool else "",
        step.partner.tool_code if step.partner else "",
    )


def order_setup(items: list[tuple[int, PlannedOperation]]) -> list[tuple[int, PlannedOperation]]:
    """Topological order of one setup's steps: a feature's steps in rule order (O1), the
    rest by stage, tool, feature order, rule order (O4, O5). items: (feature index, step)."""

    def key(item):
        fi, s = item
        return (STAGE.get(s.operation, UNKNOWN_STAGE), _tool_key(s), fi, s.order_in_feature)

    pending = sorted(items, key=key)
    done: list[tuple[int, PlannedOperation]] = []
    while pending:
        # the best step whose earlier steps (same feature, this setup) are all placed
        for i, (fi, s) in enumerate(pending):
            if not any(
                pf == fi and p.order_in_feature < s.order_in_feature
                for pf, p in pending[:i] + pending[i + 1 :]
            ):
                done.append(pending.pop(i))
                break
    return done


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def sequence_plan(
    result: OperationsResult, part: PartFeatures, stock: Stock | None = None
) -> OperationsResult:
    """Phase C on a Phase B result: setups, step order and step numbers."""
    features = {f.id: f for f in part.features}
    extra_reasons: dict[str, list[str]] = {fo.feature_id: [] for fo in result.features}

    # 1. every step to a setup group
    groups: dict[tuple, list[tuple[int, PlannedOperation]]] = {}
    labels: dict[tuple, str] = {}
    setup_reasons: dict[tuple, list[str]] = {}
    kinds_of: dict[str, set[str]] = {}
    all_kinds = step_kinds(result, part)
    ends_of = turning_ends(result, part)
    for fi, fo in enumerate(result.features):
        feature = features[fo.feature_id]
        kinds = [all_kinds[(fo.feature_id, s.order_in_feature)] for s in fo.operations]
        kinds_of[fo.feature_id] = set(kinds)
        end = None
        if "turning" in kinds:
            end, reason = ends_of[fo.feature_id]
            if reason:
                extra_reasons[fo.feature_id].append(reason)
            if feature.type == "CHAMFER_EDGE":
                extra_reasons[fo.feature_id].append(OUTSIDE_EDGE)
        for s, kind in zip(fo.operations, kinds, strict=True):
            if kind == "turning":
                key = ("turning", end)  # either end / no position: the first end (turning_ends)
            elif kind == "milling":
                key = ("milling", feature.location.face)
            else:
                key = (kind, None)
            groups.setdefault(key, []).append((fi, s))

    turned = any(k[0] == "turning" for k in groups)
    for fo in result.features:
        feature = features[fo.feature_id]
        if "milling" in kinds_of[fo.feature_id] and feature.location.face == "unknown":
            extra_reasons[fo.feature_id].append(ROUND_PART_FACE if turned else NO_FACE)

    # 2. turning: the either-end / unknown features joined the first end (turning_ends)
    ends = [e for e in ("left", "right") if ("turning", e) in groups]
    for e in ends:
        labels[("turning", e)] = end_label(e)
    faces = [f for f in FACE_ORDER if ("milling", f) in groups]
    for f in faces:
        labels[("milling", f)] = face_label(f)
        if f == "unknown":
            setup_reasons[("milling", f)] = [UNKNOWN_FACE_SETUP]
    order = [("turning", e) for e in ends] + [("milling", f) for f in faces]
    if ("external", None) in groups:
        order.append(("external", None))
        labels[("external", None)] = "outsourced"

    # 3. number the setups and steps
    numbered: dict[tuple[str, int], tuple[int, int | None]] = {}
    setups: list[Setup] = []
    step_no = 0
    for n, key in enumerate(order, start=1):
        items = order_setup(groups[key])
        for fi, s in items:
            step_no += STEP_GAP
            numbered[(result.features[fi].feature_id, s.order_in_feature)] = (step_no, n)
        fids = _unique(result.features[fi].feature_id for fi, _ in items)
        reasons = list(setup_reasons.get(key, []))
        setups.append(
            Setup(
                number=n,
                kind=key[0],
                label=labels[key],
                feature_ids=fids,
                needs_review=bool(reasons),
                review_reasons=reasons,
            )
        )
    for fi, s in groups.get(("manual", None), []):  # MANUAL_REVIEW: last, in no setup
        step_no += STEP_GAP
        numbered[(result.features[fi].feature_id, s.order_in_feature)] = (step_no, None)

    # 4. write back; check that no step comes before an earlier step of its feature
    out_features: list[FeatureOperations] = []
    for fo in result.features:
        steps = []
        for s in fo.operations:
            no, setup = numbered[(fo.feature_id, s.order_in_feature)]
            steps.append(s.model_copy(update={"step_no": no, "setup_no": setup}))
        by_rule = sorted(steps, key=lambda s: s.order_in_feature)
        if [s.step_no for s in by_rule] != sorted(s.step_no for s in by_rule):
            extra_reasons[fo.feature_id].append(NOT_IN_RULE_ORDER)
        findings = [
            *findings_of(fo),
            *(ReviewFinding(text=r) for r in _unique(extra_reasons[fo.feature_id])),
        ]
        reasons = compose(findings, steps)
        out_features.append(
            fo.model_copy(
                update={
                    "operations": steps,
                    "review_reasons": reasons,
                    "findings": findings,
                    "needs_review": bool(reasons),
                }
            )
        )

    return result.model_copy(
        update={
            "features": out_features,
            "setups": setups,
            "warnings": [*result.warnings, *_plan_warnings(out_features, setups, part, stock)],
        }
    )


def feature_places(
    kinds: dict[str, set[str]], part: PartFeatures
) -> dict[str, dict[str, str | None]]:
    """Feature id -> {setup kind: end or face}, for the kinds of setup ('turning', 'milling')
    its steps were planned in (kinds: feature id -> setup kinds). None: it was placed for want
    of an end or face (either end, no axial position, face not known)."""
    features = {f.id: f for f in part.features}
    length = part_length(part.bounding_box)
    out: dict[str, dict[str, str | None]] = {}
    for fid, ks in kinds.items():
        feature = features.get(fid)
        if feature is None:
            continue
        places: dict[str, str | None] = {}
        if "turning" in ks:
            places["turning"] = turned_end(feature, length)[0]
        if "milling" in ks:
            face = feature.location.face
            places["milling"] = None if face == "unknown" else face
        out[fid] = places
    return out


def _plan_warnings(
    features: list[FeatureOperations], setups: list[Setup], part: PartFeatures, stock: Stock | None
) -> list[str]:
    kinds = [s.kind for s in setups]
    out: list[str] = []
    if "turning" in kinds and "milling" in kinds:
        out.append(TURN_AND_MILL)
    if kinds.count("turning") > 1:
        out.append(WHICH_END)
    if kinds.count("milling") > 1:
        out.append(MILL_ORDER)
    predrills = predrill_warning(
        (s.step_no, fo.feature_id, s.operation, s.setup_no)
        for fo in features
        for s in fo.operations
    )
    if predrills:
        out.append(predrills)
    out.extend(_stock_warnings(part, stock))
    return out


PREDRILL_MARK = " steps drill on the turning axis: "


def predrill_warning(steps: Iterable[tuple[int, str, str, int | None]]) -> str | None:
    """The two-or-more lathe pre-drills warning from (step no, feature id, operation, setup)
    of the plan's steps; Phase D rebuilds it after every edit, so its step numbers are the
    current ones."""
    predrills = sorted(
        (no, f"step {no} ({fid})")
        for no, fid, operation, setup in steps
        if operation in LATHE_PREDRILLS and setup is not None
    )
    if len(predrills) < 2:
        return None
    return (
        f"{len(predrills)}{PREDRILL_MARK}"
        + ", ".join(w for _, w in predrills)
        + ". One drill followed by boring may be enough."
    )


def _stock_warnings(part: PartFeatures, stock: Stock | None) -> list[str]:
    if stock is None:
        return []
    types = {f.type for f in part.features}
    if stock.shape == "round_bar":
        missing = [
            what
            for what, ftype in (("facing to length", "TURNED_FACE"), ("parting off", "PART_OFF"))
            if ftype not in types
        ]
        if missing:
            return [
                (
                    f"Stock preparation is not in the part model, so it is not planned: "
                    f"{' and '.join(missing)}."
                )
            ]
        return []
    return [
        (
            "Stock preparation is not in the part model, so it is not planned: squaring the "
            "stock to the part's size."
        )
    ]
