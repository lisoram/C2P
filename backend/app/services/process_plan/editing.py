"""
Module 4, Phase D: the saved plan document, its edits, the warnings for risky edits and the
items a person must acknowledge before approving. Pure functions, except `check_tool`, which
reads the hand-picked tool from the shop.

Agreed 22 Dec 2026 (E2, E3, E4, A1, B1, with the changes asked for):
- the plan is one flat list of steps in plan order, numbered 10, 20, 30... after every edit;
  `step_key` (feature id + rule step, "F3.2") names a step across edits and versions;
- a feature's tolerances to check are shown on its last in-house step (a step in a turning or
  milling setup); a feature with no in-house step shows them on its last step; when every
  step of a feature is deleted they stay on the feature, with an edit warning. Never dropped;
- an edit is never blocked for being risky; it gets a warning. Edit warnings are the risks in
  the plan as it is now that the plan as generated did not have (renumbering alone never
  raises one);
- review items: every review reason of a feature or setup, every plan warning, every edit
  warning, every warning on a hand-picked tool, and (A1) a plan made from an older part model
  than the latest confirmed one. Each has a stable id: where it is + a hash of its text.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime

from app.core.errors import AppError
from app.schemas.part_model import Feature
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
from app.services.process_plan.inputs import FeatureInputs
from app.services.process_plan.operations import MANUAL_REVIEW
from app.services.process_plan.rulebook import MaterialGroup, RuleBook
from app.services.process_plan.sequencing import PREDRILL_MARK, STEP_GAP, predrill_warning
from app.services.process_plan.sizing import size_step
from app.services.process_plan.tooling import (
    LIGHT_CUTS_NOTE,
    ToolQuery,
    ToolRow,
    _Context,
    _partner_key,
    _partners,
    build_search,
    cut_kind,
    worse,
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
        if f.text:
            parts.append(f.text)
        elif f.parameter in ("Ra", "Rz") and f.value is not None:
            parts.append(f"{f.parameter} {_g(f.value)} µm")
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


def _place_tolerances(doc: PlanDocument, steps: list[PlanStep]) -> list[PlanStep]:
    kinds = _setup_kinds(doc)
    text = {f.feature_id: f.tolerance for f in doc.features}
    last: dict[str, int] = {}
    last_in_house: dict[str, int] = {}
    for i, s in enumerate(steps):
        fid = s.feature_ids[0]
        last[fid] = i
        if kinds.get(s.setup_no) in IN_HOUSE:
            last_in_house[fid] = i
    on = {last_in_house.get(fid, last[fid]): fid for fid in last if text.get(fid)}
    return [
        s.model_copy(update={"tolerance": text[on[i]] if i in on else None})
        for i, s in enumerate(steps)
    ]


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


def settle(doc: PlanDocument) -> PlanDocument:
    """After any change: renumber 10, 20, 30..., recompute the setups' features, the
    tolerance placement and the plan warnings that name step numbers."""
    steps = [s.model_copy(update={"step_no": (i + 1) * STEP_GAP}) for i, s in enumerate(doc.steps)]
    steps = _place_tolerances(doc, steps)
    return doc.model_copy(
        update={
            "steps": steps,
            "setups": _setups_from_steps(doc, steps),
            "warnings": _current_warnings(doc.warnings, steps),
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
            "tool_warnings": check.warnings,
            "status_checked_at": check.checked_at,
            "edited": True,
        }
    )
    features = doc.features
    if old.review_reason:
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
    return f"step {s.step_no} ({s.step_key} {s.operation})"


def risks(doc: PlanDocument) -> dict[tuple, str]:
    """Every risk in the plan as it is: key -> warning text. The key does not hold step
    numbers, so renumbering does not make an old risk look new."""
    out: dict[tuple, str] = {}
    kinds = _setup_kinds(doc)
    labels = {s.number: s.label for s in doc.setups}
    steps = doc.steps
    # a step before an earlier step of its feature's rule (tapping before drilling)
    for a_i, a in enumerate(steps):
        for b in steps[a_i + 1 :]:
            if a.feature_ids[0] == b.feature_ids[0] and a.order_in_feature > b.order_in_feature:
                out[("rule_order", a.step_key, b.step_key)] = (
                    f"{_label(a)} now comes before {_label(b)}: its rule does {b.operation} "
                    f"(step {b.order_in_feature}) before {a.operation} (step {a.order_in_feature})"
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
                    f"milling setup {m.setup_no} ({labels[m.setup_no]}) now comes before "
                    f"turning setup {t.setup_no} ({labels[t.setup_no]}) at {_label(m)}: "
                    "turning is planned first",
                )
    for s in steps:
        kind = kinds.get(s.setup_no)
        if s.operation == MANUAL_REVIEW or kind is None:
            continue
        outsourced = s.outsourced_by_default or s.machine_kind == "external"
        if outsourced and kind != "external":
            out[("outsourced_in_house", s.step_key)] = (
                f"{_label(s)} is outsourced by default but is now in in-house setup "
                f"{s.setup_no} ({labels[s.setup_no]})"
            )
        elif not outsourced and kind == "external":
            out[("in_house_outsourced", s.step_key)] = (
                f"{_label(s)} is done in-house but is now in the outsourced setup {s.setup_no}"
            )
        elif s.machine_kind in IN_HOUSE and kind in IN_HOUSE and s.machine_kind != kind:
            out[("machine_kind", s.step_key)] = (
                f"{_label(s)} is a {s.machine_kind} operation but is now in {kind} setup "
                f"{s.setup_no} ({labels[s.setup_no]})"
            )
    for d in doc.deleted_steps:
        g = d.step
        if not g.optional:
            out[("deleted_required", g.step_key)] = (
                f"{g.step_key} {g.operation} was deleted, but its rule does not mark it optional"
            )
        later = [
            s for s in steps
            if s.feature_ids[0] == g.feature_ids[0] and s.order_in_feature > g.order_in_feature
        ]  # fmt: skip
        if later and not g.optional:  # an optional step is one its rule may skip
            out[("deleted_needed", g.step_key)] = (
                f"{g.step_key} {g.operation} was deleted, but later steps of "
                f"{g.feature_ids[0]} come after it in its rule: "
                + ", ".join(_label(s) for s in later)
            )
    on_steps = {s.feature_ids[0] for s in steps}
    for f in doc.features:
        if f.tolerance and f.feature_id not in on_steps:
            out[("tolerance_orphan", f.feature_id)] = (
                f"every step of {f.feature_id} is deleted: its tolerance to check "
                f"({f.tolerance}) is on no step"
            )
    return out


def edit_risks(doc: PlanDocument, generated: PlanDocument) -> dict[tuple, str]:
    """The risks the plan as generated did not have."""
    base = risks(generated)
    return {key: text for key, text in risks(doc).items() if key not in base}


# ── review items ─────────────────────────────────────────────────────────────
def item(where: str, text: str) -> ReviewItem:
    digest = hashlib.sha1(f"{where}\n{text}".encode()).hexdigest()[:8]
    return ReviewItem(id=f"{where}#{digest}", where=where, text=text)


def outdated_text(planned: int, latest: int) -> str:
    return (
        f"planned from part model v{planned}; v{latest} is confirmed: the plan may not match "
        "the part"
    )


def review_items(doc: PlanDocument, latest_part_model_version: int | None) -> list[ReviewItem]:
    out: list[ReviewItem] = []
    if latest_part_model_version is not None and latest_part_model_version > doc.part_model_version:
        out.append(
            item("part_model", outdated_text(doc.part_model_version, latest_part_model_version))
        )
    out += [item("plan", w) for w in doc.warnings]
    out += [item(f"setup:{s.number}", r) for s in doc.setups for r in s.review_reasons]
    out += [item(f"feature:{f.feature_id}", r) for f in doc.features for r in f.review_reasons]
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


def _own_status(row: ToolRow, shop: str) -> str | None:
    if row.status == "waiting":
        return f"{row.tool_code} is owned in {shop} but none is free (waiting)"
    if row.status == "outsource":
        return f"{row.tool_code} is not owned in {shop} (outsource)"
    return None


def _without_light_cuts(note: str | None) -> str | None:
    if not note:
        return note
    parts = [p for p in note.split("; ") if p != LIGHT_CUTS_NOTE]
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
        return [f"the step's size is not known ({size.problem}), so {code}'s size is not checked"]
    out = [f"{size.caveat} ({code})"] if size.caveat else []
    search = build_search(row.tool_type, op, size, feature, inputs, has_deep_step)
    if isinstance(search, str):
        return [*out, f"{code}'s size cannot be checked: {search}"]
    if (
        search.query == ToolQuery(tool_type=row.tool_type)
        and search.fallback is None
        and size.size_mm is not None
    ):
        return [
            *out,
            (
                f"the step's size ({size.size_mm:g} mm) cannot be checked against a "
                f"{row.tool_type}, so {code}'s size is not checked"
            ),
        ]
    rows = await source.find_tools(search.query, iso, any_rating=True)
    if not rows and search.fallback is not None:
        rows = await source.find_tools(search.fallback, iso, any_rating=True)
    if code not in {r.tool_code for r in rows}:
        sized = f"{size.size_mm:g} mm, " if size.size_mm is not None else ""
        out.append(f"{code} does not fit this step ({sized}{size.basis})")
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
) -> ToolCheck:
    """The hand-picked tool (and partner) checked like Phase B's choice; the problems are
    warnings, never refusals. Not in the catalogue or inactive: 422 UNKNOWN_TOOL.
    setup_kind: the kind of the step's setup (C1: a tool type must fit it)."""
    iso = material.iso_group if material else None
    row = await _tool(source, edit.tool_code, iso)
    partner_row = await _tool(source, edit.partner_code, iso) if edit.partner_code else None
    warnings: list[str] = []
    op = PlannedOperation.model_validate(
        step.model_dump(include=set(PlannedOperation.model_fields))
    )
    allowed = book.tool_types_for(step.operation)

    if row.tool_type not in allowed:
        warnings.append(
            f"{row.tool_code} is a {row.tool_type}; {step.operation} uses "
            + (", ".join(allowed) if allowed else "no tool type in operation_tool_types")
        )
    if not book.fits_setup(row.tool_type, setup_kind):
        warnings.append(
            f"{row.tool_code} is a {book.tool_type_kinds[row.tool_type]} tool "
            f"({row.tool_type}) but the step is in a {setup_kind} setup"
        )
    if step.operation != MANUAL_REVIEW:
        warnings += await _size_warnings(
            source, book, iso, feature, inputs, step, op, row, has_deep_step
        )
    if material is None:
        warnings.append("material group not known, so tool suitability is not checked")
    elif row.rating == "not_recommended":
        warnings.append(f"{row.tool_code} is not recommended for ISO group {iso}")

    ctx = _Context(source=source, book=book, material=material, cache={}, machines={})
    kind = cut_kind(step.operation)
    needs = row.insert_interface is not None and (row.is_insert or row.is_holder)
    partner: ToolRow | None = None
    if row.is_insert and row.insert_interface is None:
        warnings.append(
            f"the catalogue gives {row.tool_code} no insert_interface, so no holder is matched"
        )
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
                        f"{partner_row.tool_code} is not a {wanted} for {row.tool_code}: "
                        f"insert_interface {partner_row.insert_interface} / {row.insert_interface}"
                    )
                else:
                    warnings.append(
                        f"{partner_row.tool_code} does not fit this step as the {wanted} of "
                        f"{row.tool_code} (holder type, bore size or material)"
                    )
        elif fits:
            partner = min(fits, key=lambda p: _partner_key(p, kind))
        else:
            warnings.append(f"no {wanted} in the catalogue fits {row.tool_code} for this step")
    elif partner_row is not None:
        warnings.append(
            f"{row.tool_code} takes no holder or insert, so {partner_row.tool_code} is not used"
        )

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
    note = _without_light_cuts(step.note)
    insert = next((r for r in (row, partner) if r is not None and r.is_insert), None)
    if kind == "rough" and insert and insert.chipbreaker_class == "F":
        note = f"{note}; {LIGHT_CUTS_NOTE}" if note else LIGHT_CUTS_NOTE
    preferred = step.preferred_tool_type
    tool = ToolChoice(
        tool_code=row.tool_code,
        name=row.name,
        tool_type=row.tool_type,
        origin=row.origin,
        suitability=row.rating,
        substitute_for=preferred
        if preferred and row.tool_type != preferred and row.tool_type in allowed
        else None,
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
