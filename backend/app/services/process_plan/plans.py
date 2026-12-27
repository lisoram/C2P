"""
Module 4, Phase D: saved process plans - versions, edits, approval, discard.

Agreed 22 Dec 2026 (E1-E7, A1, B1, with the changes asked for):
- one row per version, 1, 2, 3... per drawing, never reused: a discarded draft keeps its row
  (status discarded) and does not count as a draft; at most one draft per drawing;
- POST plans a new draft from the latest confirmed part model (Phases A-C);
- editing an approved version (the latest approved, with no draft) creates the next version
  as a draft copy (based_on_version) and edits that; the approved row never changes (a trigger
  refuses it). All edits of one request are applied, or none;
- approval needs every review item acknowledged (editing.review_items); the acknowledged items
  are saved with their time and who approved;
- A1: a plan made from an older part model than the latest confirmed one is flagged on read
  and is a review item; nothing is planned again by itself;
- B1: saved statuses are never changed by a read; when the shop changed after the plan's
  availability_as_of, the read flags it and shows each tool step's status now (not saved).
Phase E (agreed 23 Dec 2026, P1-P8): every read also gives the features in readable form and
a newer unconfirmed part model (a notice only, P7); the tool choices for a step (P4); the
process sheet PDF of an approved version (sheet.py).
Names (migration 0013): a version's name is kept in process_plan_names, so any version,
approved and discarded ones too, can be named without writing its row: no revision, time or
process sheet changes. A draft made from an approved version starts with a copy of its name.
Every write locks the drawing row (SELECT ... FOR UPDATE), so versions are computed safely.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.timeutils import now_ist
from app.models.process_plan import ProcessPlan, ProcessPlanName
from app.schemas.part_model import PartFeatures
from app.schemas.process_plan import (
    AcknowledgedItem,
    Approval,
    ChangeToolEdit,
    DeleteEdit,
    EditLogEntry,
    MoveEdit,
    OperationsResult,
    PartModelRef,
    PlanApproveRequest,
    PlanCreateRequest,
    PlanDiscardRequest,
    PlanDocument,
    PlanEditRequest,
    PlannedOperation,
    PlanVersionSummary,
    ProcessPlanOut,
    ToolOption,
    ToolOptions,
)
from app.services.process_plan.hardness import as_planned
from app.services.process_plan.editing import (
    apply_delete,
    apply_move,
    apply_tool,
    build_document,
    check_tool,
    edit_risks,
    find_step,
    places_of,
    review_items,
    tolerance_text,
)
from app.services.process_plan.inputs import feature_inputs
from app.services.process_plan.labels import feature_labels
from app.services.process_plan.repository import ProcessPlanRepository
from app.services.process_plan.rulebook import MaterialGroup, RuleBook
from app.services.process_plan.sequencing import setup_place, step_reach
from app.services.process_plan.service import plan_with_part
from app.services.process_plan.sheet import process_sheet_pdf
from app.services.process_plan.tooling import saved_hole, step_options, worse

TOOL_OPTIONS_LIMIT = 30


@dataclass(frozen=True)
class EditInputs:
    baseline: PlanDocument
    part: PartFeatures
    places: dict
    book: RuleBook
    material: MaterialGroup | None


def _not_found(drawing_id: uuid.UUID) -> AppError:
    return AppError(
        404,
        "PROCESS_PLAN_NOT_FOUND",
        "No process plan has been made for this drawing yet",
        {"drawing_id": str(drawing_id)},
    )


def _stale(row: ProcessPlan, given: int) -> AppError:
    return AppError(
        409,
        "STALE_REVISION",
        f"Plan version {row.version} has changed: it is at revision {row.revision}, "
        f"you sent {given}",
        {"version": row.version, "revision": row.revision},
    )


def _draft_exists(draft: ProcessPlan) -> AppError:
    return AppError(
        409,
        "PLAN_DRAFT_EXISTS",
        f"Version {draft.version} is a draft: edit, approve or discard it first",
        {"draft_version": draft.version, "revision": draft.revision},
    )


def _not_draft(row: ProcessPlan) -> AppError:
    return AppError(
        409,
        "PLAN_NOT_DRAFT",
        f"Plan version {row.version} is {row.status}, not a draft",
        {"version": row.version, "status": row.status},
    )


class ProcessPlanService:
    def __init__(self, repo: ProcessPlanRepository) -> None:
        self.repo = repo

    # ── rows ─────────────────────────────────────────────────────────────────
    async def _drawing(self, session: AsyncSession, drawing_id: uuid.UUID, lock: bool) -> None:
        sql = "SELECT id FROM drawings WHERE id = :d" + (" FOR UPDATE" if lock else "")
        if await session.scalar(text(sql), {"d": drawing_id}) is None:
            raise AppError(
                404,
                "DRAWING_NOT_FOUND",
                f"Drawing {drawing_id} does not exist",
                {"drawing_id": str(drawing_id)},
            )

    @staticmethod
    async def _rows(session: AsyncSession, drawing_id: uuid.UUID) -> list[ProcessPlan]:
        return list(
            (
                await session.execute(
                    select(ProcessPlan)
                    .where(ProcessPlan.drawing_id == drawing_id)
                    .order_by(ProcessPlan.version)
                )
            ).scalars()
        )

    async def _version(
        self, session: AsyncSession, drawing_id: uuid.UUID, version: int
    ) -> tuple[ProcessPlan, list[ProcessPlan]]:
        rows = await self._rows(session, drawing_id)
        if not rows:
            raise _not_found(drawing_id)
        row = next((r for r in rows if r.version == version), None)
        if row is None:
            raise AppError(
                404,
                "PLAN_VERSION_NOT_FOUND",
                f"The drawing has no plan version {version}",
                {"version": version, "versions": [r.version for r in rows]},
            )
        return row, rows

    @staticmethod
    async def _names(session: AsyncSession, rows: list[ProcessPlan]) -> dict[uuid.UUID, str]:
        """The names of those rows that have one."""
        found = await session.execute(
            select(ProcessPlanName.plan_id, ProcessPlanName.name).where(
                ProcessPlanName.plan_id.in_([r.id for r in rows])
            )
        )
        return {plan_id: name for plan_id, name in found}

    # ── output ───────────────────────────────────────────────────────────────
    async def _out(self, row: ProcessPlan) -> ProcessPlanOut:
        doc = PlanDocument.model_validate(row.plan_json)
        latest = await self.repo.latest_confirmed_part_model(row.drawing_id)
        latest_version = latest.version if latest else None
        now_as_of = await self.repo.availability_as_of(row.shop_code)
        changed = (
            now_as_of
            if now_as_of is not None
            and (row.availability_as_of is None or now_as_of > row.availability_as_of)
            else None
        )
        live: dict[str, str] = {}
        if changed is not None:
            tools = [s for s in doc.steps if s.tool is not None and not s.outsourced_by_default]
            codes = {
                c for s in tools for c in (s.tool.tool_code, s.partner and s.partner.tool_code) if c
            }
            now = await self.repo.shop_tools(row.shop_code).statuses(sorted(codes))
            for s in tools:
                status = now.get(s.tool.tool_code, "outsource")
                if s.partner is not None:
                    status = worse(status, now.get(s.partner.tool_code, "outsource"))
                live[s.step_key] = status
        newest = await self.repo.newest_part_model(row.drawing_id)
        newer_draft = (
            PartModelRef(version=newest[0], status=newest[1])
            if newest and newest[1] != "confirmed" and newest[0] > row.part_model_version
            else None
        )
        async with self.repo.sessions() as session:
            name = (await self._names(session, [row])).get(row.id)
        pm = await self.repo.part_model(row.part_model_id)
        labels = (
            feature_labels(PartFeatures.model_validate(pm.features_json).features) if pm else {}
        )
        return ProcessPlanOut(
            id=row.id,
            drawing_id=row.drawing_id,
            version=row.version,
            status=row.status,
            name=name,
            based_on_version=row.based_on_version,
            revision=row.revision,
            part_model_id=row.part_model_id,
            part_model_version=row.part_model_version,
            shop_code=row.shop_code,
            availability_as_of=row.availability_as_of,
            planned_at=row.planned_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
            created_by=row.created_by,
            plan=doc,
            review_items=review_items(doc, latest_version),
            approval=Approval.model_validate(row.approval_json) if row.approval_json else None,
            discarded_at=row.discarded_at,
            discarded_by=row.discarded_by,
            edit_log=[EditLogEntry.model_validate(e) for e in row.edit_log],
            latest_part_model_version=latest_version,
            part_model_outdated=latest_version is not None
            and latest_version > row.part_model_version,
            availability_changed_at=changed,
            live_statuses=live,
            newer_draft_part_model=newer_draft,
            feature_labels=labels,
        )

    # ── reads ────────────────────────────────────────────────────────────────
    async def get(self, drawing_id: uuid.UUID) -> ProcessPlanOut:
        """The latest version that is not discarded."""
        async with self.repo.sessions() as session:
            await self._drawing(session, drawing_id, lock=False)
            rows = [r for r in await self._rows(session, drawing_id) if r.status != "discarded"]
        if not rows:
            raise _not_found(drawing_id)
        return await self._out(rows[-1])

    async def get_version(self, drawing_id: uuid.UUID, version: int) -> ProcessPlanOut:
        async with self.repo.sessions() as session:
            await self._drawing(session, drawing_id, lock=False)
            row, _ = await self._version(session, drawing_id, version)
        return await self._out(row)

    async def versions(self, drawing_id: uuid.UUID) -> list[PlanVersionSummary]:
        async with self.repo.sessions() as session:
            await self._drawing(session, drawing_id, lock=False)
            rows = await self._rows(session, drawing_id)
            names = await self._names(session, rows)
        if not rows:
            raise _not_found(drawing_id)
        return [
            PlanVersionSummary(
                version=r.version,
                status=r.status,
                name=names.get(r.id),
                based_on_version=r.based_on_version,
                part_model_version=r.part_model_version,
                shop_code=r.shop_code,
                created_at=r.created_at,
                created_by=r.created_by,
                approved_at=r.approved_at,
                approved_by=r.approved_by,
                discarded_at=r.discarded_at,
                discarded_by=r.discarded_by,
            )
            for r in rows
        ]

    async def tool_options(self, drawing_id: uuid.UUID, version: int, step_key: str) -> ToolOptions:
        """P4: the tools Phase B's search finds for one step of a version, best first."""
        async with self.repo.sessions() as session:
            await self._drawing(session, drawing_id, lock=False)
            row, _ = await self._version(session, drawing_id, version)
        doc = PlanDocument.model_validate(row.plan_json)
        step = doc.steps[find_step(doc, step_key)]
        pm = await self.repo.part_model(doc.part_model_id)
        part = PartFeatures.model_validate(pm.features_json)
        book = await self.repo.rulebook()
        material = as_planned(await self.repo.material(doc.material_code), doc.iso_group)
        return await self.step_tool_options(doc, part, book, material, step, TOOL_OPTIONS_LIMIT)

    async def step_tool_options(
        self, doc: PlanDocument, part: PartFeatures, book, material, step, limit: int
    ) -> ToolOptions:
        """The tool picker's search for one step of a plan document (also Phase F's chat)."""
        fid = step.feature_ids[0]
        feature = next(f for f in part.features if f.id == fid)
        has_deep = any(
            s.operation == "DRILL_DEEP" and s.feature_ids[0] == fid
            for s in [*doc.steps, *(d.step for d in doc.deleted_steps)]
        )
        setup = next((u for u in doc.setups if u.number == step.setup_no), None)
        setup_kind = setup.kind if setup else None
        end = setup_place(setup) if setup is not None and setup.kind == "turning" else None
        served = [f for f in part.features if f.id in step.feature_ids]
        turn = (end, *step_reach(served, end, part)) if end else None
        source = self.repo.shop_tools(doc.shop_code)
        rule_id = next((f.rule_id for f in doc.features if f.feature_id == fid), None)
        hole = await saved_hole(source, doc.steps, step, feature, rule_id, book, material)
        found = await step_options(
            source,
            book,
            material,
            PlannedOperation.model_validate(
                step.model_dump(include=set(PlannedOperation.model_fields))
            ),
            feature,
            feature_inputs(feature, book.threads, material),
            has_deep,
            setup_kind,
            limit,
            turn,
            hole,
        )
        return ToolOptions(
            step_key=step.step_key,
            operation=step.operation,
            tool_types=list(found.tool_types),
            tool_type_names=[book.type_name(t) for t in found.tool_types],
            size_mm=found.size.size_mm if found.size else None,
            size_basis=found.size.basis if found.size else None,
            options=[ToolOption(tool=t, partner=p, status=s) for t, p, s in found.options],
            problems=found.problems,
        )

    async def sheet(self, drawing_id: uuid.UUID, version: int) -> tuple[str, bytes]:
        """The process sheet PDF of an approved version (file name, bytes). It is built from
        the saved row each time, and the same bytes come back on every download."""
        async with self.repo.sessions() as session:
            await self._drawing(session, drawing_id, lock=False)
            row, _ = await self._version(session, drawing_id, version)
        if row.status != "approved":
            raise AppError(
                409,
                "PLAN_NOT_APPROVED",
                f"Plan version {row.version} is {row.status}: only an approved version has a "
                "process sheet",
                {"version": row.version, "status": row.status},
            )
        plan = await self._out(row)
        file_name = await self.repo.drawing_file_name(drawing_id) or str(drawing_id)
        stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in file_name.rsplit(".", 1)[0])
        return f"process-sheet_{stem}_v{row.version}.pdf", process_sheet_pdf(plan, file_name)

    # ── create ───────────────────────────────────────────────────────────────
    async def create(
        self, drawing_id: uuid.UUID, request: PlanCreateRequest, user_name: str
    ) -> ProcessPlanOut:
        async with self.repo.sessions() as session, session.begin():
            await self._drawing(session, drawing_id, lock=True)
            rows = await self._rows(session, drawing_id)
            draft = next((r for r in rows if r.status == "draft"), None)
            if draft is not None:
                raise _draft_exists(draft)
            part, result = await plan_with_part(self.repo, drawing_id, request.shop_code)
            doc = build_document(result, {f.id: tolerance_text(f) for f in part.features})
            now = now_ist()
            row = ProcessPlan(
                id=uuid.uuid4(),
                drawing_id=drawing_id,
                version=max((r.version for r in rows), default=0) + 1,
                status="draft",
                part_model_id=result.part_model_id,
                part_model_version=result.part_model_version,
                shop_code=result.shop_code,
                availability_as_of=result.availability_as_of,
                planned_at=now,
                generated_json=result.model_dump(mode="json"),
                plan_json=doc.model_dump(mode="json"),
                edit_log=[],
                revision=1,
                created_by=user_name,
                created_at=now,
                updated_at=now,
            )
            session.add(row)
        return await self._out(row)

    # ── name ─────────────────────────────────────────────────────────────────
    async def rename(
        self, drawing_id: uuid.UUID, version: int, name: str | None
    ) -> ProcessPlanOut:
        """Set or (empty / null) remove a version's name, whatever its status. The plan's row
        is not written; of two renames the last one stays."""
        async with self.repo.sessions() as session, session.begin():
            await self._drawing(session, drawing_id, lock=True)
            row, _ = await self._version(session, drawing_id, version)
            if name:
                insert = pg_insert(ProcessPlanName).values(plan_id=row.id, name=name)
                await session.execute(
                    insert.on_conflict_do_update(
                        index_elements=[ProcessPlanName.plan_id], set_={"name": name}
                    )
                )
            else:
                await session.execute(
                    delete(ProcessPlanName).where(ProcessPlanName.plan_id == row.id)
                )
        return await self._out(row)

    # ── edit ─────────────────────────────────────────────────────────────────
    async def edit(
        self,
        drawing_id: uuid.UUID,
        request: PlanEditRequest,
        user_name: str,
        note: str | None = None,
    ) -> ProcessPlanOut:
        """note (Phase F): put on every edit-log entry of the request (an accepted chat
        proposal)."""
        async with self.repo.sessions() as session, session.begin():
            await self._drawing(session, drawing_id, lock=True)
            row, rows = await self._version(session, drawing_id, request.version)
            if row.status == "discarded":
                raise _not_draft(row)
            if row.revision != request.expected_revision:
                raise _stale(row, request.expected_revision)
            now = now_ist()
            if row.status == "approved":
                draft = next((r for r in rows if r.status == "draft"), None)
                if draft is not None:
                    raise _draft_exists(draft)
                latest = max(r.version for r in rows if r.status == "approved")
                if row.version != latest:
                    raise AppError(
                        409,
                        "NOT_LATEST_VERSION",
                        f"Version {row.version} is not the latest approved version "
                        f"({latest}); edit that one",
                        {"version": row.version, "latest_approved_version": latest},
                    )
                target = ProcessPlan(
                    id=uuid.uuid4(),
                    drawing_id=drawing_id,
                    version=max(r.version for r in rows) + 1,
                    status="draft",
                    based_on_version=row.version,
                    part_model_id=row.part_model_id,
                    part_model_version=row.part_model_version,
                    shop_code=row.shop_code,
                    availability_as_of=row.availability_as_of,
                    planned_at=row.planned_at,
                    generated_json=row.generated_json,
                    plan_json=row.plan_json,
                    edit_log=[],
                    revision=0,  # becomes 1 below
                    created_by=user_name,
                    created_at=now,
                    updated_at=now,
                )
            else:
                target = row
            doc, log = await self._apply(
                PlanDocument.model_validate(target.plan_json),
                OperationsResult.model_validate(target.generated_json),
                request,
                now,
                note,
                by=user_name,
            )
            target.plan_json = doc.model_dump(mode="json")
            target.edit_log = [
                *target.edit_log,
                *(e.model_dump(mode="json", exclude=None if e.note else {"note"}) for e in log),
            ]
            target.revision += 1
            target.updated_at = now
            if target is not row:
                session.add(target)
                name = (await self._names(session, [row])).get(row.id)
                if name is not None:
                    await session.flush()  # the new plan row first: the name points to it
                    session.add(ProcessPlanName(plan_id=target.id, name=name))
        return await self._out(target)

    async def edit_inputs(self, doc: PlanDocument, generated: OperationsResult) -> "EditInputs":
        """What `_apply` reads besides the edits (Phase F reads it once for many dry runs)."""
        baseline = build_document(generated)
        pm = await self.repo.part_model(doc.part_model_id)
        part = PartFeatures.model_validate(pm.features_json)
        return EditInputs(
            baseline=baseline,
            part=part,
            places=places_of(baseline, part),
            book=await self.repo.rulebook(),
            material=as_planned(await self.repo.material(doc.material_code), doc.iso_group),
        )

    async def _apply(
        self,
        doc: PlanDocument,
        generated: OperationsResult,
        request: PlanEditRequest,
        now,
        note: str | None = None,
        inputs: "EditInputs | None" = None,
        by: str | None = None,  # who edits; a dry run saves nothing and names no one
    ) -> tuple[PlanDocument, list[EditLogEntry]]:
        """Every edit in order on a copy; an error anywhere raises before anything is saved.
        Nothing is written here: Phase F's chat dry-runs a proposal through it (inputs: read
        once by `edit_inputs` for the same plan)."""
        if inputs is None:
            baseline = build_document(generated)
            pm = await self.repo.part_model(doc.part_model_id)
            part = PartFeatures.model_validate(pm.features_json)
            places = places_of(baseline, part)
            book = material = None
            if any(isinstance(e, ChangeToolEdit) for e in request.edits):
                book = await self.repo.rulebook()
                material = as_planned(
                    await self.repo.material(doc.material_code), doc.iso_group
                )
        else:
            baseline, part, places = inputs.baseline, inputs.part, inputs.places
            book, material = inputs.book, inputs.material
        source = self.repo.shop_tools(doc.shop_code)
        log: list[EditLogEntry] = []
        risks_before = edit_risks(doc, baseline, places)
        for edit in request.edits:
            raised: list[str] = []
            if isinstance(edit, MoveEdit):
                doc = apply_move(doc, edit)
            elif isinstance(edit, DeleteEdit):
                doc = apply_delete(doc, edit, now, by)
            else:
                step = doc.steps[find_step(doc, edit.step)]
                fid = step.feature_ids[0]
                feature = next(f for f in part.features if f.id == fid)
                inputs = feature_inputs(feature, book.threads, material)
                has_deep = any(
                    s.operation == "DRILL_DEEP" and s.feature_ids[0] == fid
                    for s in [*doc.steps, *(d.step for d in doc.deleted_steps)]
                )
                setup = next((u for u in doc.setups if u.number == step.setup_no), None)
                setup_kind = setup.kind if setup else None
                end = setup_place(setup) if setup is not None and setup.kind == "turning" else None
                served = [f for f in part.features if f.id in step.feature_ids]
                turn = (end, *step_reach(served, end, part)) if end else None
                rule_id = next((f.rule_id for f in doc.features if f.feature_id == fid), None)
                hole = await saved_hole(source, doc.steps, step, feature, rule_id, book, material)
                check = await check_tool(
                    source,
                    book,
                    material,
                    feature,
                    inputs,
                    step,
                    edit,
                    has_deep,
                    now,
                    setup_kind,
                    turn,
                    hole,
                )
                doc = apply_tool(doc, edit, check)
                raised += check.warnings
            risks_now = edit_risks(doc, baseline, places)
            raised += [t for k, t in risks_now.items() if k not in risks_before]
            risks_before = risks_now
            doc = doc.model_copy(update={"edit_warnings": list(risks_now.values())})
            log.append(
                EditLogEntry(
                    at=now,
                    by=by,
                    op=edit.op,
                    step=edit.step,
                    details=edit.model_dump(exclude={"op", "step"}, exclude_none=True),
                    warnings_raised=raised,
                    note=note,
                )
            )
        return doc, log

    # ── approve / discard ────────────────────────────────────────────────────
    async def approve(
        self, drawing_id: uuid.UUID, request: PlanApproveRequest, user_name: str
    ) -> ProcessPlanOut:
        async with self.repo.sessions() as session, session.begin():
            await self._drawing(session, drawing_id, lock=True)
            row, _ = await self._version(session, drawing_id, request.version)
            if row.status != "draft":
                raise _not_draft(row)
            if row.revision != request.expected_revision:
                raise _stale(row, request.expected_revision)
            doc = PlanDocument.model_validate(row.plan_json)
            latest = await self.repo.latest_confirmed_part_model(drawing_id)
            items = review_items(doc, latest.version if latest else None)
            given = set(request.acknowledged)
            missing = [i for i in items if i.id not in given]
            if missing:
                raise AppError(
                    409,
                    "REVIEW_NOT_ACKNOWLEDGED",
                    f"{len(missing)} review item(s) must be acknowledged before approving",
                    {
                        "missing": [i.model_dump() for i in missing],
                        "version": row.version,
                        "revision": row.revision,
                    },
                )
            now = now_ist()
            approval = Approval(
                approved_by=user_name,
                approved_at=now,
                acknowledged=[
                    AcknowledgedItem(**i.model_dump(), acknowledged_at=now) for i in items
                ],
            )
            row.status = "approved"
            row.approved_at = now
            row.approved_by = user_name
            row.approval_json = approval.model_dump(mode="json")
            row.revision += 1
            row.updated_at = now
        return await self._out(row)

    async def discard(
        self, drawing_id: uuid.UUID, request: PlanDiscardRequest, user_name: str
    ) -> ProcessPlanOut:
        """The draft becomes discarded; its row and version number stay."""
        async with self.repo.sessions() as session, session.begin():
            await self._drawing(session, drawing_id, lock=True)
            rows = await self._rows(session, drawing_id)
            if not any(r.status == "draft" for r in rows):
                raise AppError(
                    409,
                    "NOTHING_TO_DISCARD",
                    "The drawing has no draft plan to discard",
                    {"drawing_id": str(drawing_id)},
                )
            row, _ = await self._version(session, drawing_id, request.version)
            if row.status != "draft":
                raise _not_draft(row)
            if row.revision != request.expected_revision:
                raise _stale(row, request.expected_revision)
            now = now_ist()
            row.status = "discarded"
            row.discarded_at = now
            row.discarded_by = user_name
            row.revision += 1
            row.updated_at = now
        return await self._out(row)
