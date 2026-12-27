"""
Module 4, Phase D: the saved plan document, its edits, the warnings for risky edits and the
items a person must acknowledge before approving. Pure functions, except `check_tool`, which
reads the hand-picked tool from the shop.

Agreed 22 Dec 2026 (E2, E3, E4, A1, B1, with the changes asked for):
- the plan is one flat list of steps in plan order, numbered 10, 20, 30... after every edit;
  `step_key` (feature id + rule step, "F3.2") names a step across edits and versions;
- a feature's tolerances to check are shown on its last in-house step (a step in a turning or
  milling setup) in the method's order (24 Dec 2026: not the plan's order, so a roughing step
  moved after its finishing step does not take them); a feature with no in-house step shows
  them on its last step in the method's order; a deleted step's go to the last step left.
  When every step of a feature is deleted they stay on the feature, with an edit warning.
  Never dropped;
- an edit is never blocked for being risky; it gets a warning. Edit warnings are the risks in
  the plan as it is now that the plan as generated did not have (renumbering alone never
  raises one);
- (24 Dec 2026) a step moved to a setup of another face or end than its feature's warns
  (`feature_places`); a feature placed for want of a face or end (either end, no axial
  position, face not known) has none, so moving it never warns;
- review items: every review reason of a feature or setup, every plan warning, every edit
  warning, every warning on a hand-picked tool, and (A1) a plan made from an older part model
  than the latest confirmed one. Each has a stable id: where it is + a hash of its text.
- (B4, 24 Dec 2026) the review reasons of several features are grouped (`features:F5,F6`):
  the same text once; the same check with other numbers (one line each, equal once every
  number is masked) once, with one line per feature for the words that differ. Different
  checks are never grouped, nor texts that name other features (a feature id is not masked), nor reasons of setups, steps or the plan. Each step still refers
  to the item ("Review: R3"). An approved plan keeps the items as acknowledged.

Wording (agreed 23 Dec 2026): after every change a feature's review reasons are worded again
from its findings and its steps' findings (deleted steps included, as before), so a tool
picked by hand takes its step out of the item. The spot drill's and the countersink's notes
are completed from the plan as it is (`hint`). A plan saved before has no findings or hints and
keeps its texts as saved.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime

from app.core.errors import AppError
from app.schemas.part_model import Feature, PartFeatures
from app.schemas.process_plan import (
    ChangeToolEdit,
    DeletedStep,
    DeleteEdit,
    MoveEdit,
    OperationsResult,
    PartnerChoice,
    PlanDocument,
    PlanFeature,
    PlannedOperation,
    PlanStep,
    ReviewItem,
    Setup,
    ToolChoice,
)
from app.services.process_plan.inputs import FeatureInputs, finish_text
from app.services.process_plan.lathe import StartHole, is_lathe_predrill
from app.services.process_plan.operations import MANUAL_REVIEW
from app.services.process_plan.rulebook import MaterialGroup, RuleBook
from app.services.process_plan.sequencing import (
    PREDRILL_MARK,
    STEP_GAP,
    feature_places,
    predrill_warning,
    setup_place,
)
from app.services.process_plan.sizing import size_step
from app.services.process_plan.tooling import (
    ToolQuery,
    ToolRow,
    _Context,
    _partner_key,
    _partners,
    build_search,
    cut_kind,
    entry_finding,
    no_holder_text,
    picked_turning_texts,
    soft_insert,
    suits_hole,
    worse,
)
from app.services.process_plan.wording import (
    LIGHT_CUTS_NOTE,
    NOTES,
    cap,
    compose,
    countersink_hint,
    fact_text,
    joined,
    lower,
    spot_drill_hint,
    with_article,
)

IN_HOUSE = ("turning", "milling")


def step_key(feature_id: str, order_in_feature: int) -> str:
    return f"{feature_id}.{order_in_feature}"


# ── the tolerance to check ───────────────────────────────────────────────────
def _g(x: float) -> str:
    return f"{x:g}"


def tolerance_text(feature: Feature) -> str | None:
    """The feature's tolerances, finish and form limits as the drawing gives them."""
    parts: list[str] = []
    for t in feature.tolerances:
        if t.text:
            parts.append(t.text)
        elif t.fit_code:
            parts.append(t.fit_code)
        elif t.tol_type == "plus_minus" and t.upper_mm is not None and t.lower_mm is not None:
            parts.append(f"{t.upper_mm:+g}/{t.lower_mm:+g} mm")
        elif t.tol_type == "limits" and t.upper_mm is not None and t.lower_mm is not None:
            parts.append(f"{_g(t.lower_mm)}–{_g(t.upper_mm)} mm")
    p = feature.params
    if p.thread_class:
        parts.append(f"thread class {p.thread_class}")
    if not feature.tolerances and p.it_grade is not None:
        parts.append(f"IT{p.it_grade}")
    for f in feature.surface_finishes:
        if shown := finish_text(f):  # B3, B6: "250 µin (Ra 6.3 µm)", "N8 (Ra 3.2 µm)"
            parts.append(shown)
    if not feature.surface_finishes:
        if p.ra is not None:
            parts.append(f"Ra {_g(p.ra)} µm")
        if p.floor_ra is not None:
            parts.append(f"floor Ra {_g(p.floor_ra)} µm")
    if p.flatness is not None:
        parts.append(f"flatness {_g(p.flatness)} mm")
    if p.position_tol is not None:
        parts.append(f"position {_g(p.position_tol)} mm")
    parts = list(dict.fromkeys(parts))
    return "; ".join(parts) or None


# ── the document ─────────────────────────────────────────────────────────────
_OP_FIELDS = tuple(f for f in PlannedOperation.model_fields if f not in ("step_no", "setup_no"))


def build_document(
    result: OperationsResult, tolerances: dict[str, str | None] | None = None
) -> PlanDocument:
    """The saved plan from a Phase A-C result. tolerances: feature id -> text."""
    tolerances = tolerances or {}
    features, steps = [], []
    for fo in result.features:
        features.append(
            PlanFeature(
                feature_id=fo.feature_id,
                feature_type=fo.feature_type,
                quantity=fo.quantity,
                rule_id=fo.rule_id,
                rule_description=fo.rule_description,
                needs_review=fo.needs_review,
                review_reasons=fo.review_reasons,
                findings=fo.findings,
                inputs=fo.inputs,
                tolerance=tolerances.get(fo.feature_id),
            )
        )
        for op in fo.operations:
            steps.append(
                PlanStep(
                    step_key=step_key(fo.feature_id, op.order_in_feature),
                    step_no=op.step_no,
                    setup_no=op.setup_no,
                    **op.model_dump(include=set(_OP_FIELDS)),
                )
            )
    steps.sort(key=lambda s: s.step_no)
    doc = PlanDocument(
        part_model_id=result.part_model_id,
        part_model_version=result.part_model_version,
        shop_code=result.shop_code,
        availability_as_of=result.availability_as_of,
        material_code=result.material_code,
        iso_group=result.iso_group,
        warnings=result.warnings,
        setups=result.setups,
        features=features,
        steps=steps,
    )
    return settle(doc)


def _setup_kinds(doc: PlanDocument) -> dict[int, str]:
    return {s.number: s.kind for s in doc.setups}


# B5 (24 Dec 2026): notes that say a step may be skipped (rule_operations.note, as written and
# in plain words); not shown on a step that holds the tolerance, which is never optional
SKIP_NOTES = frozenset(
    {"Skip if roughing already meets IT/Ra", NOTES["Skip if roughing already meets IT/Ra"][0]}
)


def _place_tolerances(doc: PlanDocument, steps: list[PlanStep]) -> list[PlanStep]:
    """Each feature's tolerances on its last in-house step in the method's order, else its
    last step in the method's order. B5: the step that holds them is not optional (the rule's
    flag is overridden; its "skip if roughing already meets..." note goes)."""
    kinds = _setup_kinds(doc)
    text = {f.feature_id: f.tolerance for f in doc.features}
    last: dict[str, int] = {}
    last_in_house: dict[str, int] = {}

    def later(at: dict[str, int], fid: str, i: int) -> None:
        if fid not in at or steps[i].order_in_feature > steps[at[fid]].order_in_feature:
            at[fid] = i

    for i, s in enumerate(steps):
        fid = s.feature_ids[0]
        later(last, fid, i)
        if kinds.get(s.setup_no) in IN_HOUSE:
            later(last_in_house, fid, i)
    on = {last_in_house.get(fid, last[fid]): fid for fid in last if text.get(fid)}
    out = []
    for i, s in enumerate(steps):
        update: dict = {"tolerance": text[on[i]] if i in on else None}
        if i in on and s.optional:
            update |= {"optional": False, "note": None if s.note in SKIP_NOTES else s.note}
        out.append(s.model_copy(update=update))
    return out


def _setups_from_steps(doc: PlanDocument, steps: list[PlanStep]) -> list[Setup]:
    out = []
    for setup in doc.setups:
        fids = list(dict.fromkeys(s.feature_ids[0] for s in steps if s.setup_no == setup.number))
        out.append(setup.model_copy(update={"feature_ids": fids}))
    return out


def _current_warnings(warnings: list[str], steps: list[PlanStep]) -> list[str]:
    """Plan warnings that name step numbers, rebuilt from the steps as they are now (the
    lathe pre-drill warning; it goes when fewer than two pre-drills are left)."""
    now = predrill_warning((s.step_no, s.feature_ids[0], s.operation, s.setup_no) for s in steps)
    at = next((i for i, w in enumerate(warnings) if PREDRILL_MARK in w), None)
    if at is None:
        return [*warnings, now] if now else list(warnings)
    rest = [w for i, w in enumerate(warnings) if i != at]
    if now:
        rest.insert(at, now)
    return rest


def _features_worded(doc: PlanDocument, steps: list[PlanStep]) -> list[PlanFeature]:
    """Each feature's review reasons worded from its findings and its steps' (wording)."""
    of: dict[str, list[PlanStep]] = {}
    for s in [*steps, *(d.step for d in doc.deleted_steps)]:
        of.setdefault(s.feature_ids[0], []).append(s)
    out = []
    for f in doc.features:
        if f.findings is not None:  # a plan saved before the wording keeps its texts
            reasons = compose(f.findings, of.get(f.feature_id, []))
            f = f.model_copy(update={"review_reasons": reasons, "needs_review": bool(reasons)})
        out.append(f)
    return out


def _with_hints(doc: PlanDocument, steps: list[PlanStep]) -> list[PlanStep]:
    """The spot drill's and the countersink's notes from the plan as it is now."""
    deleted = [d.step for d in doc.deleted_steps]
    out = []
    for s in steps:
        if s.note_hint is not None:
            fid = s.feature_ids[0]
            same = [(x, False) for x in steps if x.feature_ids[0] == fid] + [
                (x, True) for x in deleted if x.feature_ids[0] == fid
            ]
            if s.note_hint == "spot_drill":
                later = [
                    (x, gone) for x, gone in same
                    if x.operation.startswith("DRILL") and x.order_in_feature > s.order_in_feature
                ]  # fmt: skip
                drill, gone = min(later, key=lambda t: t[0].order_in_feature, default=(None, False))
                hint = spot_drill_hint(drill, gone)
            else:
                earlier = [
                    (x, gone) for x, gone in same
                    if x.operation == "SPOT_DRILL" and x.order_in_feature < s.order_in_feature
                ]  # fmt: skip
                spot, gone = max(
                    earlier, key=lambda t: t[0].order_in_feature, default=(None, False)
                )
                hint = countersink_hint(spot, gone)
            s = s.model_copy(update={"hint": hint})
        out.append(s)
    return out


def settle(doc: PlanDocument) -> PlanDocument:
    """After any change: renumber 10, 20, 30..., recompute the setups' features, the
    tolerance placement, the plan warnings that name step numbers, the features' review
    reasons and the notes completed from the plan (wording)."""
    steps = [s.model_copy(update={"step_no": (i + 1) * STEP_GAP}) for i, s in enumerate(doc.steps)]
    steps = _with_hints(doc, steps)
    steps = _place_tolerances(doc, steps)
    return doc.model_copy(
        update={
            "steps": steps,
            "setups": _setups_from_steps(doc, steps),
            "warnings": _current_warnings(doc.warnings, steps),
            "features": _features_worded(doc, steps),
        }
    )


# ── edits ────────────────────────────────────────────────────────────────────
def _step_not_found(doc: PlanDocument, key: str) -> AppError:
    deleted = any(d.step.step_key == key for d in doc.deleted_steps)
    return AppError(
        404,
        "STEP_NOT_FOUND",
        f"Step {key} is deleted from this plan" if deleted else f"The plan has no step {key}",
        {"step": key, "deleted": deleted},
    )


def find_step(doc: PlanDocument, key: str) -> int:
    for i, s in enumerate(doc.steps):
        if s.step_key == key:
            return i
    raise _step_not_found(doc, key)


def _invalid(message: str, details: dict) -> AppError:
    return AppError(422, "INVALID_EDIT", message, details)


def apply_move(doc: PlanDocument, edit: MoveEdit) -> PlanDocument:
    anchor_key = edit.before or edit.after
    i = find_step(doc, edit.step)
    find_step(doc, anchor_key)
    if anchor_key == edit.step:
        raise _invalid("A step cannot be moved next to itself", {"step": edit.step})
    if edit.setup_no is not None and edit.setup_no not in _setup_kinds(doc):
        raise _invalid(
            f"The plan has no setup {edit.setup_no}",
            {"setup_no": edit.setup_no, "setups": [s.number for s in doc.setups]},
        )
    steps = list(doc.steps)
    moving = steps.pop(i)
    j = next(k for k, s in enumerate(steps) if s.step_key == anchor_key)
    anchor = steps[j]
    setup_no = edit.setup_no if edit.setup_no is not None else anchor.setup_no
    steps.insert(
        j if edit.before else j + 1,
        moving.model_copy(update={"setup_no": setup_no, "edited": True}),
    )
    return settle(doc.model_copy(update={"steps": steps}))


def apply_delete(doc: PlanDocument, edit: DeleteEdit, at: datetime, by: str | None) -> PlanDocument:
    i = find_step(doc, edit.step)
    steps = list(doc.steps)
    gone = steps.pop(i)
    deleted = [
        *doc.deleted_steps,
        DeletedStep(step=gone.model_copy(update={"tolerance": None}), deleted_at=at, deleted_by=by),
    ]
    return settle(doc.model_copy(update={"steps": steps, "deleted_steps": deleted}))


def apply_tool(doc: PlanDocument, edit: ChangeToolEdit, check: "ToolCheck") -> PlanDocument:
    """Put a checked tool on the step; the step's old review reason (from Phase B) goes from
    its feature, since the tool's own warnings replace it."""
    i = find_step(doc, edit.step)
    old = doc.steps[i]
    steps = list(doc.steps)
    steps[i] = old.model_copy(
        update={
            "tool": check.tool,
            "partner": check.partner,
            "status": check.status,
            "note": check.note,
            "review_reason": None,
            "findings": [] if old.findings is not None else None,
            "tool_warnings": check.warnings,
            "status_checked_at": check.checked_at,
            "edited": True,
        }
    )
    features = doc.features
    if old.review_reason and old.findings is None:  # a plan saved before the wording
        stale = f"step {old.order_in_feature} {old.operation}: {old.review_reason}"
        features = []
        for f in doc.features:
            if f.feature_id == old.feature_ids[0] and stale in f.review_reasons:
                reasons = [r for r in f.review_reasons if r != stale]
                f = f.model_copy(update={"review_reasons": reasons, "needs_review": bool(reasons)})
            features.append(f)
    return settle(doc.model_copy(update={"steps": steps, "features": features}))


# ── risky edits ──────────────────────────────────────────────────────────────
def _label(s: PlanStep) -> str:
    return f"step {s.step_no} ({lower(s.operation_name)}, {s.feature_ids[0]})"


def _place_text(kind: str, place: str) -> str:
    return (
        f"is turned from the {place} end (as drawn)"
        if kind == "turning"
        else f"is on the {place} face"
    )


def places_of(generated: PlanDocument, part: PartFeatures) -> dict[str, dict[str, str | None]]:
    """Where each feature is (sequencing.feature_places), for the setup kinds the plan as
    generated has its steps in."""
    kinds = _setup_kinds(generated)
    of: dict[str, set[str]] = {}
    for s in generated.steps:
        if kinds.get(s.setup_no) in IN_HOUSE:
            of.setdefault(s.feature_ids[0], set()).add(kinds[s.setup_no])
    return feature_places(of, part)


def risks(
    doc: PlanDocument, places: dict[str, dict[str, str | None]] | None = None
) -> dict[tuple, str]:
    """Every risk in the plan as it is: key -> warning text. The key does not hold step
    numbers, so renumbering does not make an old risk look new. places: where each feature
    is (`places_of`); without it a step in a setup of another face or end is not checked."""
    out: dict[tuple, str] = {}
    kinds = _setup_kinds(doc)
    labels = {s.number: s.label for s in doc.setups}
    steps = doc.steps
    # a step before an earlier step of its feature's rule (tapping before drilling)
    for a_i, a in enumerate(steps):
        for b in steps[a_i + 1 :]:
            if a.feature_ids[0] == b.feature_ids[0] and a.order_in_feature > b.order_in_feature:
                out[("rule_order", a.step_key, b.step_key)] = (
                    f"{cap(_label(a))} now comes before {_label(b)}, but the method does "
                    f"{lower(b.operation_name)} before {lower(a.operation_name)}."
                )
    # a milling setup before a turning setup
    for m_i, m in enumerate(steps):
        if kinds.get(m.setup_no) != "milling":
            continue
        for t in steps[m_i + 1 :]:
            if kinds.get(t.setup_no) == "turning":
                key = ("setup_order", m.setup_no, t.setup_no)
                out.setdefault(
                    key,
                    f"Milling setup {m.setup_no} ({labels[m.setup_no]}) now comes before "
                    f"turning setup {t.setup_no} ({labels[t.setup_no]}) at {_label(m)}. "
                    "Turning is planned first.",
                )
    for s in steps:
        kind = kinds.get(s.setup_no)
        if s.operation == MANUAL_REVIEW or kind is None:
            continue
        outsourced = s.outsourced_by_default or s.machine_kind == "external"
        if outsourced and kind != "external":
            out[("outsourced_in_house", s.step_key)] = (
                f"{cap(_label(s))} is normally outsourced, but is now in in-house setup "
                f"{s.setup_no} ({labels[s.setup_no]})."
            )
        elif not outsourced and kind == "external":
            out[("in_house_outsourced", s.step_key)] = (
                f"{cap(_label(s))} is done in-house, but is now in the outsourced setup "
                f"{s.setup_no}."
            )
        elif s.machine_kind in IN_HOUSE and kind in IN_HOUSE and s.machine_kind != kind:
            out[("machine_kind", s.step_key)] = (
                f"{cap(_label(s))} is a {s.machine_kind} step, but is now in {kind} setup "
                f"{s.setup_no} ({labels[s.setup_no]})."
            )
        elif kind in IN_HOUSE and places:
            fid = s.feature_ids[0]
            at = places.get(fid, {})
            setup = next(u for u in doc.setups if u.number == s.setup_no)
            # its place in this kind of setup (None: placed for want of one, not checked);
            # planned in the other kind only: its place there
            if kind in at:
                want = (kind, at[kind]) if at[kind] else None
            else:
                want = next(((k, p) for k, p in at.items() if p), None)
            if want and (want[0] != kind or setup_place(setup) != want[1]):
                out[("setup_place", s.step_key)] = (
                    f"{cap(_label(s))} is now in {kind} setup {s.setup_no} "
                    f"({labels[s.setup_no]}), but {fid} {_place_text(*want)}."
                )
    for d in doc.deleted_steps:
        g = d.step
        if not g.optional:
            out[("deleted_required", g.step_key)] = (
                f"{cap(lower(g.operation_name))} for {g.feature_ids[0]} was deleted, but the "
                "method does not mark it as optional."
            )
        later = [
            s for s in steps
            if s.feature_ids[0] == g.feature_ids[0] and s.order_in_feature > g.order_in_feature
        ]  # fmt: skip
        if later and not g.optional:  # an optional step is one its rule may skip
            out[("deleted_needed", g.step_key)] = (
                f"{cap(lower(g.operation_name))} for {g.feature_ids[0]} was deleted, but later "
                f"steps of {g.feature_ids[0]} follow it in the method: "
                + joined(_label(s) for s in later)
                + "."
            )
    on_steps = {s.feature_ids[0] for s in steps}
    for f in doc.features:
        if f.tolerance and f.feature_id not in on_steps:
            out[("tolerance_orphan", f.feature_id)] = (
                f"Every step of {f.feature_id} is deleted, so its tolerance to check "
                f"({f.tolerance}) is on no step."
            )
    return out


def edit_risks(
    doc: PlanDocument,
    generated: PlanDocument,
    places: dict[str, dict[str, str | None]] | None = None,
) -> dict[tuple, str]:
    """The risks the plan as generated did not have."""
    base = risks(generated, places)
    return {key: text for key, text in risks(doc, places).items() if key not in base}


# ── review items ─────────────────────────────────────────────────────────────
def item(where: str, text: str) -> ReviewItem:
    digest = hashlib.sha1(f"{where}\n{text}".encode()).hexdigest()[:8]
    return ReviewItem(id=f"{where}#{digest}", where=where, text=text)


def outdated_text(planned: int, latest: int) -> str:
    return (
        f"Planned from part model v{planned}, but v{latest} is now confirmed: the plan may not "
        "match the part."
    )


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_FEATURE_OR_NUMBER = re.compile(r"(\bF\d+\b)|\d+(?:[.,]\d+)*")


def _masked(text: str) -> str:
    """The text with its numbers masked, but not its feature ids: texts that name other
    features are not the same check (24 Dec 2026)."""
    return _FEATURE_OR_NUMBER.sub(lambda m: m.group(1) or "#", text)


FEATURES = "features:"


def group_feature_reasons(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """(feature id, reason) → (where, text), in order of first appearance. The same text of
    several features is one item; single-line texts equal once their numbers are masked are one
    item, one line per feature (`_with_lines`). Multi-line texts are grouped only when equal."""
    groups: dict[str, list[tuple[str, str]]] = {}
    for fid, text in pairs:
        key = text if "\n" in text else _masked(text)
        groups.setdefault(key, []).append((fid, text))
    out: list[tuple[str, str]] = []
    for members in groups.values():
        fids = list(dict.fromkeys(fid for fid, _ in members))
        texts = list(dict.fromkeys(text for _, text in members))
        if len(fids) == 1:  # one feature: its reasons as they are
            out += [(f"feature:{fid}", text) for fid, text in members]
        elif len(texts) == 1:
            out.append((FEATURES + ",".join(fids), texts[0]))
        else:
            out.append((FEATURES + ",".join(fids), _with_lines(members)))
    return out


def _open(words: list[str]) -> int:
    """Brackets opened and not closed in these words (negative: closed and not opened)."""
    text = " ".join(words)
    return text.count("(") - text.count(")") + text.count("[") - text.count("]")


def _with_lines(members: list[tuple[str, str]]) -> str:
    """The words all texts share at the start and the end, "…" for the rest, then one line per
    feature with its own words; never splitting a bracket. When the shared words are fewer
    than a feature's own, one line per feature with its whole text."""
    words = [text.split(" ") for _, text in members]
    head = 0
    while all(len(w) > head and w[head] == words[0][head] for w in words):
        head += 1
    tail = 0
    while all(len(w) - head > tail and w[-1 - tail] == words[0][-1 - tail] for w in words):
        tail += 1
    while True:  # a bracket opened in a feature's words closes in them (else the tail gives way)
        opened = [_open(w[head : len(w) - tail]) for w in words]
        if any(o > 0 for o in opened) and tail:
            tail -= 1
        elif any(o < 0 for o in opened) and head:
            head -= 1
        else:
            break
    own = [w[head : len(w) - tail] for w in words]
    if head + tail < max(len(o) for o in own):
        return "\n".join(f"{fid}: {text}" for fid, text in members)
    shared = " ".join([*words[0][:head], "…", *words[0][len(words[0]) - tail :]])
    return "\n".join([shared, *(f"{fid}: {' '.join(o)}" for (fid, _), o in zip(members, own))])


def group_fids(where: str) -> list[str]:
    """The features an item is on: "feature:F3" → [F3]; "features:F5,F6" → [F5, F6]."""
    kind, _, ref = where.partition(":")
    return ref.split(",") if kind == "features" else [ref] if kind == "feature" else []


def review_items(doc: PlanDocument, latest_part_model_version: int | None) -> list[ReviewItem]:
    out: list[ReviewItem] = []
    if latest_part_model_version is not None and latest_part_model_version > doc.part_model_version:
        out.append(
            item("part_model", outdated_text(doc.part_model_version, latest_part_model_version))
        )
    out += [item("plan", w) for w in doc.warnings]
    out += [item(f"setup:{s.number}", r) for s in doc.setups for r in s.review_reasons]
    reasons = [(f.feature_id, r) for f in doc.features for r in dict.fromkeys(f.review_reasons)]
    out += [item(where, text) for where, text in group_feature_reasons(reasons)]
    out += [item(f"step:{s.step_key}", w) for s in doc.steps for w in s.tool_warnings]
    out += [item("edit", w) for w in doc.edit_warnings]
    return list({i.id: i for i in out}.values())


# ── a tool chosen by hand ────────────────────────────────────────────────────
@dataclass(frozen=True)
class ToolCheck:
    tool: ToolChoice
    partner: PartnerChoice | None
    status: str
    note: str | None
    warnings: list[str]
    checked_at: datetime


def _unknown_tool(code: str, found: bool) -> AppError:
    return AppError(
        422,
        "UNKNOWN_TOOL",
        f"Tool {code} is not active in the catalogue" if found else f"No catalogue tool {code}",
        {"tool_code": code},
    )


async def _tool(source, code: str, iso: str | None) -> ToolRow:
    found = await source.tool(code, iso)
    if found is None or not found[1]:
        raise _unknown_tool(code, found is not None)
    return found[0]


def size_not_checked_text(size_mm: float, type_name: str, code: str) -> str:
    """The warning on a hand-picked tool whose type the step's size cannot be checked against
    (Phase F: a chat proposal lets it through only for a matching finishing insert)."""
    return (
        f"This step's size ({size_mm:g} mm) cannot be checked against {with_article(type_name)}, "
        f"so the size of {code} is not checked."
    )


def is_size_not_checked(warning: str, type_name: str, code: str) -> bool:
    """Is the warning size_not_checked_text(<any size>, type_name, code)?"""
    head, sep, tail = warning.partition(" mm) cannot be checked against ")
    lead = "This step's size ("
    if not sep or not head.startswith(lead):
        return False
    try:
        float(head[len(lead) :])
    except ValueError:
        return False
    return tail == f"{with_article(type_name)}, so the size of {code} is not checked."


def waiting_text(code: str, shop: str) -> str:
    """The warning on a tool that is owned but busy (Phase F: the only warning a chat
    proposal may raise)."""
    return f"{code} is owned in shop {shop}, but none is free now (waiting)."


def _own_status(row: ToolRow, shop: str) -> str | None:
    if row.status == "waiting":
        return waiting_text(row.tool_code, shop)
    if row.status == "outsource":
        return f"{row.tool_code} is not owned in shop {shop} (outsource)."
    return None


_OLD_LIGHT_CUTS = "finishing insert (chipbreaker F) on a roughing step, so take light cuts"


def _without_light_cuts(note: str | None) -> str | None:
    if not note:
        return note
    if note == LIGHT_CUTS_NOTE:
        return None
    note = note.removesuffix(f" {LIGHT_CUTS_NOTE}")
    parts = [p for p in note.split("; ") if p != _OLD_LIGHT_CUTS]  # a plan saved before
    return "; ".join(parts) or None


async def _size_warnings(
    source,
    book: RuleBook,
    iso: str | None,
    feature: Feature,
    inputs: FeatureInputs,
    step: PlanStep,
    op: PlannedOperation,
    row: ToolRow,
    has_deep_step: bool,
) -> list[str]:
    """The hand-picked tool against the step's size, with the Phase B size rules and search
    for the tool's own type. A size that is not known or cannot be checked always says so
    (also for a tool type the operation does not allow)."""
    code = row.tool_code
    size = size_step(step.size_rule, step.size_param, feature, inputs.facts, inputs.thread, book)
    if size.problem:
        return [
            (f"This step's size is not known, so the size of {code} is not checked. {size.problem}")
        ]
    out = [f"{code}: {lower(size.caveat)}"] if size.caveat else []
    search = build_search(row.tool_type, op, size, feature, inputs, has_deep_step)
    if isinstance(search, str):
        return [*out, f"The size of {code} cannot be checked. {search}"]
    if (
        search.query == ToolQuery(tool_type=row.tool_type)
        and search.fallback is None
        and size.size_mm is not None
    ):
        return [*out, size_not_checked_text(size.size_mm, book.type_name(row.tool_type), code)]
    rows = await source.find_tools(search.query, iso, any_rating=True)
    if not rows and search.fallback is not None:
        rows = await source.find_tools(search.fallback, iso, any_rating=True)
    if code not in {r.tool_code for r in rows}:
        needs = f"{size.size_mm:g} mm: " if size.size_mm is not None else ""
        out.append(f"{code} does not fit this step. It needs {needs}{size.basis}.")
    return out


async def check_tool(
    source,
    book: RuleBook,
    material: MaterialGroup | None,
    feature: Feature,
    inputs: FeatureInputs,
    step: PlanStep,
    edit: ChangeToolEdit,
    has_deep_step: bool,
    now: datetime,
    setup_kind: str | None = None,
    turn: tuple[str, float | None, str | None] | None = None,
    hole: StartHole | None = None,
) -> ToolCheck:
    """The hand-picked tool (and partner) checked like Phase B's choice; the problems are
    warnings, never refusals. Not in the catalogue or inactive: 422 UNKNOWN_TOOL.
    setup_kind: the kind of the step's setup (C1: a tool type must fit it). turn: in a turning
    setup, its end, how far the step must reach from it and why not (sequencing.step_reach;
    B7 chamfer, B2 bar reach and drill depth). hole: the hole an internal step starts from (B2:
    does the bar enter it; lathe.start_hole)."""
    iso = material.iso_group if material else None
    row = await _tool(source, edit.tool_code, iso)
    partner_row = await _tool(source, edit.partner_code, iso) if edit.partner_code else None
    warnings: list[str] = []
    op = PlannedOperation.model_validate(
        step.model_dump(include=set(PlannedOperation.model_fields))
    )
    if turn is not None and is_lathe_predrill(op):
        op = op.model_copy(update={"reach_mm": turn[1]})  # B2: never an untrusted depth
    allowed = book.tool_types_for(step.operation)

    type_name = lower(book.type_name(row.tool_type))
    a_type = with_article(book.type_name(row.tool_type))
    if row.tool_type not in allowed:
        uses = (
            f"{lower(step.operation_name)} uses: "
            + "; ".join(lower(book.type_name(t)) for t in allowed)
            if allowed
            else f"the tooling data lists no tool type for {lower(step.operation_name)}"
        )
        warnings.append(f"{row.tool_code} is {a_type}, but {uses}.")
    if not book.fits_setup(row.tool_type, setup_kind):
        warnings.append(
            f"{row.tool_code} is a {book.tool_type_kinds[row.tool_type]} tool ({type_name}), "
            f"but the step is in a {setup_kind} setup."
        )
    if step.operation != MANUAL_REVIEW:
        warnings += await _size_warnings(
            source, book, iso, feature, inputs, step, op, row, has_deep_step
        )
    if not suits_hole(row, feature):
        hole_is = "is blind" if feature.params.through is False else "is not known to be through"
        warnings.append(
            f"{row.tool_code} is listed for through holes only, but this hole {hole_is}."
        )
    if material is None:
        warnings.append(
            f"{fact_text('material group', feature.type)} {row.tool_code} was not checked "
            "against the material."
        )
    elif row.rating == "not_recommended":
        warnings.append(f"{row.tool_code} is not recommended for ISO material group {iso}.")

    ctx = _Context(source=source, book=book, material=material, cache={}, machines={})
    kind = cut_kind(step.operation)
    needs = row.insert_interface is not None and (row.is_insert or row.is_holder)
    partner: ToolRow | None = None
    if row.is_insert and row.insert_interface is None:
        warnings.append(no_holder_text(row.tool_code))
    if needs:
        fits = (await _partners(ctx, [row], op, inputs)).get(
            (row.is_insert, row.insert_interface), []
        )
        wanted = "holder" if row.is_insert else "insert"
        if partner_row is not None:
            partner = partner_row
            if partner_row.tool_code not in {p.tool_code for p in fits}:
                if partner_row.insert_interface != row.insert_interface or not (
                    partner_row.is_holder if row.is_insert else partner_row.is_insert
                ):
                    warnings.append(
                        f"{partner_row.tool_code} is not a {wanted} for {row.tool_code}: their "
                        f"insert seats differ ({partner_row.insert_interface} and "
                        f"{row.insert_interface})."
                    )
                else:
                    warnings.append(
                        f"{partner_row.tool_code} does not fit this step as the {wanted} of "
                        f"{row.tool_code} (holder type, bore size or material)."
                    )
        elif fits:
            partner = min(fits, key=lambda p: _partner_key(p, kind))
        else:
            warnings.append(f"No {wanted} in the catalogue fits {row.tool_code} for this step.")
    elif partner_row is not None:
        warnings.append(
            f"{row.tool_code} takes no holder or insert, so {partner_row.tool_code} is not used."
        )

    warnings += picked_turning_texts(op, (row, partner), feature, setup_kind, turn)
    if (entry := entry_finding((row, partner), hole)[0]) is not None:
        warnings.append(entry)
    for r in (row, partner):
        if r is not None and (w := _own_status(r, source.shop_code)):
            warnings.append(w)
    status = (
        "outsource"
        if step.outsourced_by_default
        else worse(row.status, partner.status)
        if partner
        else row.status
    )
    note = _without_light_cuts(step.note)  # a plan saved before: the note goes
    insert = next((r for r in (row, partner) if r is not None and r.is_insert), None)
    if kind == "rough" and (what := soft_insert(insert)):
        warnings.append(f"{insert.tool_code} is {what}, on a roughing step.")
    preferred = step.preferred_tool_type
    if preferred and not book.fits_setup(preferred, setup_kind):
        preferred = None  # B7: replaced to fit the machine, so no tool is "in place of" it
    substitute = (
        preferred if preferred and row.tool_type != preferred and row.tool_type in allowed else None
    )
    tool = ToolChoice(
        tool_code=row.tool_code,
        name=row.name,
        tool_type=row.tool_type,
        origin=row.origin,
        suitability=row.rating,
        substitute_for=substitute,
        type_name=book.type_name(row.tool_type),
        substitute_name=book.type_name(substitute) if substitute else None,
    )
    partner_choice = (
        PartnerChoice(
            tool_code=partner.tool_code,
            name=partner.name,
            tool_type=partner.tool_type,
            status=partner.status,
        )
        if partner
        else None
    )
    return ToolCheck(tool, partner_choice, status, note, list(dict.fromkeys(warnings)), now)
