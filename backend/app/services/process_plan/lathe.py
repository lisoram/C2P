"""
Module 4: lathe checks agreed 24 Dec 2026 (B2, B7). Pure functions; tooling.py and
service.py call them.

B2 - one drill for coaxial bores, rough boring when the drill leaves too much:
- The lathe pre-drills (DRILL_LATHE sized BORE_PREDRILL) of the features turned from one end
  are merged into one step: the drill of the feature with the smallest pre-drill size (its
  step, its size rule), listing every feature it serves (`feature_ids`, that feature first),
  with the depth it must reach from the face of that end (`reach_mm`, the farthest of them).
  Every lathe pre-drill gets `reach_mm` when it is known. Drills sized another way (to the
  finished size, before reaming) are never merged.
- Rough boring is required for a bore when its drill (its own or the shared one) is more than
  1 mm (Phase B's pre-drill window) under the bore's own pre-drill size, or no drill within
  that window is in the catalogue: an optional rough boring step is made required, and a
  method without one gets one, said on the step ("Added by the plan...").
- An added rough boring step is the tooling data's own rough boring step (rule_operations):
  of the feature's methods first, in priority order, else of any method.
- The hole an internal step starts from (`start_hole`): what the last boring step before it
  leaves (an optional one skipped), else the drill's hole. A boring bar, internal grooving
  holder or threading bar must enter it: its minimum bore (tools.min_bore_mm, else ISO 13399
  DMIN in params) at most that hole. Not known (no drill chosen, no stock, a groove's bore):
  a review item, never assumed.

B7 - can the lathe chamfer's insert cut it:
- A holder with lead angle kapr (tools.kapr_deg) and an insert with included angle eps
  (ISO 1832 shape letter, the first letter of its insert seat) moving towards the chuck cut
  a chamfer facing the end it is turned from (outward) at up to kapr to the axis, and one
  facing away from that end (inward) at up to 180 - kapr - eps (the trailing edge). No margin
  (agreed): an angle equal to a limit is "at the limit" (review item).
- The part model does not say which way a chamfer faces, nor whether its angle is to the
  axis or to the end face: every reading is checked; any that cannot be cut or is at a limit
  is a review item naming the readings.
"""

from dataclasses import dataclass

from app.schemas.part_model import Feature, PartFeatures
from app.schemas.process_plan import FeatureOperations, OperationsResult, PlannedOperation
from app.services.process_plan.inputs import feature_inputs
from app.services.process_plan.rulebook import MaterialGroup, RuleBook, RuleStep
from app.services.process_plan.sequencing import (
    LATHE_PREDRILLS,
    end_label,
    step_kinds,
    step_reach,
    turning_ends,
)
from app.services.process_plan.sizing import bore_size, size_step
from app.services.process_plan.wording import joined, plain_note

ROUGH_BORE = "TURN_ID_ROUGH"
# ISO 1832 insert shape letters -> included angle (degrees); R (round) and others: not checked
INSERT_ANGLE_DEG: dict[str, float] = {
    "C": 80, "D": 55, "E": 75, "M": 86, "V": 35, "S": 90, "T": 60, "W": 80,
}  # fmt: skip
_EPS = 1e-9


def _g(x: float) -> str:
    return f"{x:g}"


def is_lathe_predrill(step: PlannedOperation) -> bool:
    return step.operation in LATHE_PREDRILLS and step.size_rule == "BORE_PREDRILL"


# ── B2: one drill for the coaxial bores of one end ──────────────────────────────
@dataclass(frozen=True)
class _Drill:
    fi: int  # feature index
    oi: int  # operation index
    target: float  # its own pre-drill size
    reach: float | None


def merge_lathe_predrills(
    result: OperationsResult, part: PartFeatures, book: RuleBook, material: MaterialGroup | None
) -> OperationsResult:
    """Phase A result -> the same with one lathe pre-drill per end (see the module doc)."""
    features = {f.id: f for f in part.features}
    kinds = step_kinds(result, part)
    ends = turning_ends(result, part)
    by_end: dict[str, list[_Drill]] = {}
    reach_of: dict[tuple[int, int], float | None] = {}
    for fi, fo in enumerate(result.features):
        feature = features[fo.feature_id]
        for oi, s in enumerate(fo.operations):
            if not is_lathe_predrill(s) or kinds[(fo.feature_id, s.order_in_feature)] != "turning":
                continue
            end = ends[fo.feature_id][0]
            reach = step_reach([feature], end, part)[0]  # None: not known or not trusted
            reach_of[(fi, oi)] = reach
            inputs = feature_inputs(feature, book.threads, material)
            size = size_step(s.size_rule, s.size_param, feature, inputs.facts, inputs.thread, book)
            if size.size_mm is not None:
                by_end.setdefault(end, []).append(_Drill(fi, oi, size.size_mm, reach))
    shared: dict[tuple[int, int], tuple[list[str], float | None, str]] = {}
    gone: set[tuple[int, int]] = set()
    for end, drills in by_end.items():
        if len(drills) < 2:
            continue
        lead = min(drills, key=lambda d: (d.target, d.fi))
        order = [lead, *sorted((d for d in drills if d is not lead), key=lambda d: d.fi)]
        fids = [result.features[d.fi].feature_id for d in order]
        reach = step_reach([features[f] for f in fids], end, part)[0]
        note = (
            f"One drill for {joined(fids)} (on the turning axis, from the {end_label(end)}): "
            f"sized for the smallest, {fids[0]}."
        )
        shared[(lead.fi, lead.oi)] = (fids, reach, note)
        gone |= {(d.fi, d.oi) for d in drills if d is not lead}
    out: list[FeatureOperations] = []
    for fi, fo in enumerate(result.features):
        ops = []
        for oi, s in enumerate(fo.operations):
            if (fi, oi) in gone:
                continue
            if (fi, oi) in shared:
                fids, reach, note = shared[(fi, oi)]
                text = f"{s.note} {note}" if s.note else note
                s = s.model_copy(update={"feature_ids": fids, "reach_mm": reach, "note": text})
            elif (fi, oi) in reach_of:
                s = s.model_copy(update={"reach_mm": reach_of[(fi, oi)]})
            ops.append(s)
        out.append(fo.model_copy(update={"operations": ops}))
    return result.model_copy(update={"features": out})


def own_predrill(book: RuleBook, rule_id: str | None) -> RuleStep | None:
    """The feature's method's lathe pre-drill (rule step), if it has one."""
    if rule_id is None:
        return None
    return next(
        (
            s
            for s in book.steps_for(rule_id)
            if s.operation in LATHE_PREDRILLS and s.size_rule == "BORE_PREDRILL"
        ),
        None,
    )


def rough_template(book: RuleBook, feature_type: str) -> RuleStep | None:
    """The tooling data's rough boring step: of the feature type's methods (priority order)
    first, else of any method (the rule book's order)."""
    own = [s for r in book.rules_for(feature_type) for s in book.steps_for(r.rule_id)]
    every = [s for r in book.every_rule() for s in book.steps_for(r.rule_id)]
    return next((s for s in [*own, *every] if s.operation == ROUGH_BORE), None)


def rough_step(book: RuleBook, template: RuleStep, fid: str, order: int, why: str):
    op = book.operation_types[template.operation]
    note, hint = plain_note(template.note)
    added = f"Added by the plan (the method has no rough boring): {why}."
    return PlannedOperation(
        feature_ids=[fid],
        order_in_feature=order,
        operation=template.operation,
        operation_name=op.name,
        machine_kind=op.machine_kind,
        outsourced_by_default=op.outsourced_by_default,
        optional=False,
        preferred_tool_type=template.preferred_tool_type,
        size_rule=template.size_rule,
        size_param=template.size_param,
        note=f"{added} {note}" if note else added,
        note_hint=hint,
    )


def stock_words(
    D: float, bore_words: str, stock: float, drill: float | None, largest: float | None,
    target: float, window: float,
) -> str:  # fmt: skip
    """Why rough boring is needed, in words."""
    if drill is not None:
        left = (D - drill) / 2
        return (
            f"the drill (Ø{_g(drill)}) leaves {_g(round(left, 2))} mm per side on {bore_words}, "
            f"more than the {_g(stock)} mm the method leaves for finish boring"
        )
    if largest is not None and largest < target:
        left = (D - largest) / 2
        return (
            f"the drill can be at most Ø{_g(largest)} (the largest in the catalogue), which "
            f"leaves {_g(round(left, 2))} mm per side on {bore_words}, more than the "
            f"{_g(stock)} mm the method leaves for finish boring"
        )
    return (
        f"the catalogue has no drill within {_g(window)} mm under Ø{_g(target)}, so the drill "
        f"leaves more than the {_g(stock)} mm per side the method leaves for finish boring on "
        f"{bore_words}"
    )


# ── B2: the hole an internal step starts from (the bar must enter it) ──────────────
ID_PASSES = frozenset({"TURN_ID_ROUGH", "TURN_ID_FINISH"})


@dataclass(frozen=True)
class Pass:
    """A boring step of the feature, as `start_hole` reads it."""

    operation: str
    order: float
    optional: bool
    size_mm: float | None


@dataclass(frozen=True)
class StartHole:
    """d: its diameter, None when not known. words: known, "the Ø40 hole the drill (X)
    leaves"; not known, "the hole this step starts from is not known (why)"."""

    d: float | None
    words: str


def _not_known(why: str) -> StartHole:
    return StartHole(None, f"the hole this step starts from is not known ({why})")


def start_hole(
    operation: str,
    order: float,
    passes: list[Pass],
    drill: tuple[str | None, float | None] | None,
    bore: float | None,
    stock: float | None,
) -> StartHole:
    """The hole an internal step (boring, internal threading or grooving) starts from: what the
    last boring step before it in the feature leaves, an optional one skipped (it may not be
    done), else the drill's hole. Rough boring leaves the bore less the stock per side the
    method leaves for finish boring (its pre-drill's size_param, as `stock_words` says);
    finish boring leaves its size. drill: (code, Ø) of the lathe pre-drill serving the
    feature, (None, None) when it has no tool, None when no drill serves it. An internal
    groove: the part model does not link it to the bore it is cut in, so not known."""
    if operation == "GROOVE_ID":
        return _not_known("the part model does not say which bore this groove is cut in")
    before = [p for p in passes if p.operation in ID_PASSES and p.order < order and not p.optional]
    if before:
        last = max(before, key=lambda p: p.order)
        if last.operation == "TURN_ID_FINISH":
            if last.size_mm is None:
                return _not_known("the finish boring before it has no size")
            return StartHole(
                last.size_mm, f"the Ø{_g(last.size_mm)} bore the finish boring before it leaves"
            )
        if bore is None or stock is None:
            return _not_known("the method gives no stock for finish boring, so what rough "
                              "boring leaves is not known")  # fmt: skip
        d = round(bore - 2 * stock, 3)
        return StartHole(d, f"the Ø{_g(d)} hole rough boring leaves ({_g(stock)} mm per side, "
                            f"the stock the method leaves for finish boring, on Ø{_g(bore)})")  # fmt: skip
    if drill is None:
        return _not_known("no drill is planned before it")
    code, dc = drill
    if dc is None:
        return _not_known("no drill is chosen for the drilling step before it")
    return StartHole(dc, f"the Ø{_g(dc)} hole the drill ({code}) leaves")


def bore_of(feature: Feature, book: RuleBook, material: MaterialGroup | None):
    """(bore diameter, its words) a lathe pre-drill is for, or None."""
    inputs = feature_inputs(feature, book.threads, material)
    if inputs.facts.D is None:
        return None
    return bore_size(inputs.facts.D, inputs.thread)


# ── B7: can the chosen insert and holder cut the chamfer ────────────────────────
def insert_angle(interface: str | None) -> tuple[str | None, float | None]:
    """(ISO 1832 shape letter, included angle) from an insert seat ("C-C-09" -> C, 80)."""
    letter = (interface or "")[:1].upper() or None
    return letter, INSERT_ANGLE_DEG.get(letter or "")


def _state(beta: float, limit: float) -> str:
    if beta < limit - _EPS:
        return "yes"
    return "limit" if abs(beta - limit) <= _EPS else "no"


def _states(angle: float, kapr: float, eps: float) -> tuple[list[float], float, dict]:
    """(the readings' angles to the axis, the limit facing away, (direction, angle) -> state)."""
    away = 180 - kapr - eps
    betas = sorted({angle, 90 - angle})
    states = {(d, b): _state(b, kapr if d == "toward" else away) for d in ("toward", "away")
              for b in betas}  # fmt: skip
    return betas, away, states


def readings_cut(feature: Feature, end: str, kapr: float | None, interface: str | None):
    """(readings the holder and insert can cut, at the limit included; all readings), or None
    when the angle, the lead angle or the insert shape is not known. A reading: the chamfer's
    angle to the axis (angle, or 90 - angle) and which way it faces."""
    angle = feature.params.angle
    eps = insert_angle(interface)[1]
    if angle is None or not 0 < angle < 90 or kapr is None or eps is None:
        return None
    _, _, states = _states(angle, kapr, eps)
    return sum(v != "no" for v in states.values()), len(states)


def chamfer_check(
    feature: Feature,
    end: str,
    holder_code: str | None,
    kapr: float | None,
    insert_code: str | None,
    interface: str | None,
) -> tuple[bool, str | None]:
    """(cut in every reading, the review text or None)."""
    who = f"holder {holder_code}" if holder_code else "the holder"
    angle = feature.params.angle
    letter, eps = insert_angle(interface)
    if angle is None or not 0 < angle < 90:
        return False, (
            f"The chamfer angle is not known, so whether {who} with insert {insert_code} can "
            "cut it is not checked. Check the drawing."
        )
    if kapr is None:
        return False, (
            f"The catalogue gives no lead angle for {who}, so whether it can cut this "
            f"{_g(angle)}° chamfer is not checked. Check it."
        )
    if eps is None:
        return False, (
            f"Insert {insert_code} has a shape ({letter or 'not given'}) whose included angle "
            f"this program does not have (ISO 1832 shapes C, D, E, M, S, T, V, W), so whether it "
            f"can cut this {_g(angle)}° chamfer is not checked. Check it."
        )
    betas, away, states = _states(angle, kapr, eps)
    if all(v == "yes" for v in states.values()):
        return True, None
    if len(betas) > 1:
        ref = (
            f"This chamfer is {_g(angle)}°: to the axis, or to the end face "
            f"({_g(90 - angle)}° to the axis). The part model says neither which, nor which way "
            "the chamfer faces."
        )
    else:
        ref = (
            f"This chamfer is {_g(angle)}° to the axis. The part model does not say which way it "
            "faces."
        )
    lines = []
    for d, where in (("toward", f"the {end_label(end)}"), ("away", "the other end")):
        limit = kapr if d == "toward" else away
        bad = [b for b in betas if states[(d, b)] == "no"]
        edge = [b for b in betas if states[(d, b)] == "limit"]
        parts = []
        if bad:
            at = "" if len(bad) == len(betas) else f" at {joined(_g(b) + '°' for b in bad)}"
            parts.append(f"it cannot be cut{at} (at most {_g(limit)}° to the axis)")
        if edge:
            parts.append(
                f"{joined(_g(b) + '°' for b in edge)} to the axis is exactly at the limit "
                f"({_g(limit)}°), with no clearance left: check it"
            )
        if parts:
            lines.append(f"If it faces {where}, " + "; ".join(parts) + ".")
    text = (
        f"{who[:1].upper()}{who[1:]} ({_g(kapr)}°) with insert {insert_code} "
        f"({letter}-shape, {_g(eps)}°, ISO 1832), cutting towards the chuck from the "
        f"{end_label(end)}, cuts a chamfer facing that end at up to {_g(kapr)}° to the axis, and "
        f"one facing the other end at up to {_g(away)}° (180° − {_g(kapr)}° − {_g(eps)}°). {ref}"
    )
    tail = (
        "Check the drawing; if it cannot be cut from this end, turn it from the other end or "
        "choose a holder that can."
    )
    return False, "\n".join([text, *lines, tail])
