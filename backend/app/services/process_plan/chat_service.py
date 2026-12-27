"""
Module 4, Phase F1: the constraints chat's fixed questions on a saved plan version, and
accepting a proposal (chat.py has the rules; this reads the plan and the database).

A proposal is dry-run through the plan's own edit code (ProcessPlanService._apply, which
writes nothing), so its table shows the status and the warnings each edit gets when it is
accepted. Accepting builds the proposal again from the plan as it is now, refuses it when it
is no longer the one shown, and saves every edit in one PATCH (all or none, expected_revision;
an approved version gives the next draft).
"""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field

from app.core.errors import AppError
from app.core.timeutils import now_ist
from app.models.process_plan import ProcessPlan
from app.schemas.part_model import PartFeatures
from app.schemas.process_plan import (
    ChangeToolEdit,
    OperationsResult,
    PlanDocument,
    PlanEditRequest,
    PlanFeature,
    PlanStep,
    ToolOptions,
)
from app.schemas.process_plan_chat import (
    PROPOSING,
    ChatAccept,
    ChatAccepted,
    ChatAnswer,
    ChatAsk,
    ChatProposal,
    ChatUnderstand,
    ChatUnderstood,
    StepNote,
)
from app.services.process_plan.hardness import as_planned
from app.services.process_plan import chat, chat_reading, chat_wording
from app.services.process_plan.editing import find_step, is_size_not_checked
from app.services.process_plan.inputs import feature_inputs
from app.services.process_plan.labels import feature_labels
from app.services.process_plan.plans import TOOL_OPTIONS_LIMIT, EditInputs, ProcessPlanService
from app.services.process_plan.rulebook import MaterialGroup, RuleBook
from app.services.process_plan.tooling import cut_kind
from app.services.process_plan.wording import cap, lower

logger = logging.getLogger(__name__)

CHAT_TIME_LIMIT_S = 30  # one question; accepting gets twice this (build again + save)
CHECKS_PER_STEP = 10  # dry-run checks of candidates per step, at most


@dataclass
class _Plan:
    drawing_id: uuid.UUID
    row: ProcessPlan
    doc: PlanDocument
    part: PartFeatures
    book: RuleBook
    material: MaterialGroup | None
    status_now: dict[str, str | None]
    labels: dict[str, str]
    locked: str | None  # why the version cannot be changed; None: it can
    creates_version: int | None  # approved: the draft version accepting creates
    generated: OperationsResult
    inputs: EditInputs | None = None  # read once, for the dry runs
    attrs: dict[str, chat.ToolAttrs] = field(default_factory=dict)
    checks: dict[tuple, list[str]] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=lambda: {"searches": 0, "checks": 0})


def _locked(row: ProcessPlan, rows: list[ProcessPlan]) -> tuple[str | None, int | None]:
    """Why edits to the version would be refused (plans.edit), and the version they create."""
    if row.status == "discarded":
        return f"Version {row.version} is discarded, so it cannot be changed.", None
    if row.status == "draft":
        return None, None
    draft = next((r for r in rows if r.status == "draft"), None)
    if draft is not None:
        return (
            (
                f"Version {row.version} is approved and version {draft.version} is a draft: ask on "
                "the draft."
            ),
            None,
        )
    latest = max(r.version for r in rows if r.status == "approved")
    if row.version != latest:
        return (
            (
                f"Version {row.version} is not the latest approved version ({latest}): ask on that "
                "one."
            ),
            None,
        )
    return None, max(r.version for r in rows) + 1


def _label(ask: ChatAsk) -> str:
    if ask.question == "prefer":
        return f"Prefer {chat.PREFERENCE_WORDS[ask.prefer]}"
    if ask.question == "use_tool":
        return f"Use {ask.tool_code}"
    return chat.LABELS[ask.question]


class PlanChatService:
    def __init__(self, plans: ProcessPlanService, word: chat_wording.Worder | None = None) -> None:
        """word: the wording model (Phase F3); None: answers are not worded."""
        self.plans = plans
        self.repo = plans.repo
        self.word = word

    # ── reading the plan ─────────────────────────────────────────────────────
    async def _plan(self, drawing_id: uuid.UUID, version: int) -> _Plan:
        async with self.repo.sessions() as session:
            await self.plans._drawing(session, drawing_id, lock=False)
            row, rows = await self.plans._version(session, drawing_id, version)
        doc = PlanDocument.model_validate(row.plan_json)
        pm = await self.repo.part_model(doc.part_model_id)
        part = PartFeatures.model_validate(pm.features_json)
        book = await self.repo.rulebook()
        material = as_planned(await self.repo.material(doc.material_code), doc.iso_group)
        now = await self.repo.shop_tools(doc.shop_code).statuses(sorted(chat.tool_codes(doc.steps)))
        locked, creates = _locked(row, rows)
        return _Plan(
            drawing_id=drawing_id,
            row=row,
            doc=doc,
            part=part,
            book=book,
            material=material,
            status_now={s.step_key: chat.step_status_now(s, now) for s in doc.steps},
            labels=feature_labels(part.features),
            locked=locked,
            creates_version=creates,
            generated=OperationsResult.model_validate(row.generated_json),
        )

    async def _options(
        self, p: _Plan, step: PlanStep, limit: int = TOOL_OPTIONS_LIMIT
    ) -> ToolOptions:
        p.counts["searches"] += 1
        return await self.plans.step_tool_options(p.doc, p.part, p.book, p.material, step, limit)

    @staticmethod
    def _scope(p: _Plan, ask: ChatAsk) -> list[PlanStep]:
        if ask.step_keys is None:
            return list(p.doc.steps)
        idx = sorted({find_step(p.doc, k) for k in ask.step_keys})  # 404 STEP_NOT_FOUND
        return [p.doc.steps[i] for i in idx]

    @staticmethod
    def _feature(p: _Plan, step: PlanStep) -> tuple[PlanFeature, object]:
        fid = step.feature_ids[0]
        pf = next(f for f in p.doc.features if f.feature_id == fid)
        feature = next(f for f in p.part.features if f.id == fid)
        return pf, feature

    def _step_line(self, p: _Plan, s: PlanStep) -> str:
        label = p.labels.get(s.feature_ids[0], s.feature_ids[0])
        return f"Step {s.step_no}: {lower(s.operation_name)}, for {label}."

    def _answer(self, p: _Plan, ask: ChatAsk, **kw) -> ChatAnswer:
        return ChatAnswer(
            question=ask.question,
            version=p.row.version,
            revision=p.row.revision,
            plan_status=p.row.status,
            **kw,
        )

    # ── the proposal ─────────────────────────────────────────────────────────
    async def _proposal(
        self, p: _Plan, ask: ChatAsk, edits: list[ChangeToolEdit]
    ) -> tuple[ChatProposal | None, list[StepNote]]:
        """The proposal of the edits, dry-run together. An edit that raises a warning (but
        owned and busy) together with the others is dropped, with a note, and the rest are
        run again, until none does."""
        dropped: list[StepNote] = []
        if not edits or p.locked:
            return None, dropped
        if p.inputs is None:
            p.inputs = await self.plans.edit_inputs(p.doc, p.generated)
        while edits:
            request = PlanEditRequest(
                version=p.row.version, expected_revision=p.row.revision, edits=edits
            )
            after, log = await self.plans._apply(
                p.doc, p.generated, request, now_ist(), inputs=p.inputs
            )
            rows = chat.proposal_rows(p.doc, after, edits, log, p.status_now, p.labels)
            await self._attrs(p, [c for r in rows
                                  for c in (r.old_tool, r.old_partner, r.new_tool, r.new_partner)])  # fmt: skip
            bad = {}
            for r in rows:
                s = p.doc.steps[find_step(p.doc, r.step_key)]
                size_ok, _ = self._size_ok(p, s, (r.new_tool, r.new_partner))
                codes = (r.new_tool, r.new_partner)
                if b := chat.blocking(r.warnings, codes, p.doc.shop_code, size_ok):
                    bad[r.step_key] = b
            if not bad:
                break
            for e in edits:
                if e.step in bad:
                    s = p.doc.steps[find_step(p.doc, e.step)]
                    dropped.append(chat.note(s, (
                        f"{e.tool_code} is not proposed: with the other changes it raises a "
                        f"warning ({bad[e.step][0]})"
                    )))  # fmt: skip
            edits = [e for e in edits if e.step not in bad]
        if not edits:
            return None, dropped
        key = ask.model_dump(mode="json", include={"question", "step_keys", "prefer", "topic"})
        if ask.tool_code is not None:  # only then: every other proposal keeps its id
            key["tool_code"] = ask.tool_code
        return ChatProposal(
            proposal_id=chat.proposal_id(p.drawing_id, p.row.version, p.row.revision, key, rows),
            version=p.row.version,
            revision=p.row.revision,
            creates_version=p.creates_version,
            rows=rows,
            edits=edits,
            distinct_tools_before=len(chat.tool_codes(p.doc.steps)),
            distinct_tools_after=len(chat.tool_codes(after.steps)),
        ), dropped

    def _locked_line(self, p: _Plan) -> list[str]:
        return [p.locked] if p.locked else []

    # ── questions ────────────────────────────────────────────────────────────
    async def ask(self, drawing_id: uuid.UUID, ask: ChatAsk, word: bool = True) -> ChatAnswer:
        """One question, within CHAT_TIME_LIMIT_S (504 CHAT_TIMEOUT), logged with its time and
        how many searches and dry-run checks it made."""
        started = time.monotonic()
        where = {"drawing_id": str(drawing_id), "version": ask.version, "question": ask.question}
        p = None
        try:
            async with asyncio.timeout(CHAT_TIME_LIMIT_S):
                p = await self._plan(drawing_id, ask.version)
                scope = self._scope(p, ask)
                answer = await getattr(self, f"_q_{ask.question}")(p, ask, scope)
        except TimeoutError:
            logger.warning(
                "plan chat timed out",
                extra={**where, **(p.counts if p else {}), "seconds": CHAT_TIME_LIMIT_S},
            )
            raise AppError(
                504,
                "CHAT_TIMEOUT",
                f"The chat took longer than {CHAT_TIME_LIMIT_S} s and was stopped; nothing was "
                "changed",
                where,
            ) from None
        logger.info(
            "plan chat answered",
            extra={
                **where,
                **p.counts,
                "edits": len(answer.proposal.edits) if answer.proposal else 0,
                "duration_ms": round((time.monotonic() - started) * 1000),
            },
        )
        if word and self.word is not None:
            answer = await self._word(drawing_id, ask, answer)
        return answer

    async def _word(self, drawing_id: uuid.UUID, ask: ChatAsk, answer: ChatAnswer) -> ChatAnswer:
        """Phase F3: the model's checked wording, alongside the code's answer (8 s, no
        retry). Logged with the checks that failed (their kind and the code, number or word
        that failed them) or the error's type and status code; never a text."""
        started = time.monotonic()
        w = await chat_wording.word(self.word, _label(ask), answer)
        logger.info(
            "plan chat worded",
            extra={
                "drawing_id": str(drawing_id),
                "version": ask.version,
                "question": ask.question,
                "status": w.status,
                "problems": [{"kind": x.kind, "token": x.token} for x in w.problems],
                **(w.failure.log() if w.failure else {}),
                "model": chat_reading.reading_model(),
                "prompt_version": chat_wording.PROMPT_VERSION,
                "duration_ms": round((time.monotonic() - started) * 1000),
            },
        )
        return answer.model_copy(
            update={
                "wording": w.text,
                "wording_status": w.status,
                "wording_note": chat_wording.WORDING_NOTES.get(w.status),
            }
        )

    async def understand(
        self, drawing_id: uuid.UUID, request: ChatUnderstand, interpret: chat_reading.Interpreter
    ) -> ChatUnderstood:
        """Phase F2: the message read as one fixed question (one model call, checked by
        code), then answered as that question; or a clarification. Asking changes nothing.
        Logged without the message: its length and what it was read as."""
        started = time.monotonic()
        p = await self._plan(drawing_id, request.version)
        briefs = chat_reading.step_briefs(p.doc.steps, p.labels, p.status_now)
        reading, failure = await chat_reading.read(interpret, request.message, briefs)
        if reading is None:
            checked = chat_reading.Checked(None, chat_reading.clarify(failure.reason), False,
                                           failure.reason)  # fmt: skip
        else:
            checked = chat_reading.check(reading, request.version, p.doc.steps, p.labels)
        ask = checked.ask
        logger.info(
            "plan chat read",
            extra={
                "drawing_id": str(drawing_id),
                "version": request.version,
                "message_length": len(request.message),
                "outcome": checked.outcome,
                "question": ask.question if ask else (reading.question if reading else None),
                "prefer": ask.prefer if ask else None,
                "topic": ask.topic if ask else None,
                "steps": len(ask.step_keys or []) if ask else None,
                "more_requests": checked.more_requests,
                **(failure.log() if failure else {}),
                "model": chat_reading.reading_model(),
                "prompt_version": chat_reading.PROMPT_VERSION,
                "duration_ms": round((time.monotonic() - started) * 1000),
            },
        )
        if ask is None:
            return ChatUnderstood(clarification=checked.clarification)
        return ChatUnderstood(
            reading=chat_reading.reading_line(ask, p.doc.steps),
            ask=ask,
            answer=await self.ask(drawing_id, ask),
            more_requests=chat_reading.MORE_REQUESTS if checked.more_requests else None,
        )

    async def _q_explain_step(self, p: _Plan, ask: ChatAsk, scope: list[PlanStep]) -> ChatAnswer:
        s = scope[0]
        pf, feature = self._feature(p, s)
        facts = feature_inputs(feature, p.book.threads, p.material).facts
        lines = [self._step_line(p, s)]
        lines += chat.method_facts(p.book, pf.feature_type, pf.rule_id, facts)
        lines += chat.tool_facts(s, p.doc.iso_group, p.status_now.get(s.step_key))
        if s.tool is not None and not s.outsourced_by_default:
            found = await self._options(p, s)
            if (where := chat.place_in_search(s, found.options, TOOL_OPTIONS_LIMIT)) is not None:
                lines.append(where)
        if s.review_reason:
            lines.append(f"To review: {s.review_reason}")
        lines += [f"Warning on the tool: {w}" for w in s.tool_warnings]
        if s.tolerance:
            lines.append(f"Tolerance to check on this step: {s.tolerance}")
        return self._answer(p, ask, answer=lines, facts=lines)

    async def _q_explain_method(self, p: _Plan, ask: ChatAsk, scope: list[PlanStep]) -> ChatAnswer:
        s = scope[0]
        pf, feature = self._feature(p, s)
        facts = feature_inputs(feature, p.book.threads, p.material).facts
        lines = [self._step_line(p, s)]
        need = [f"IT{pf.inputs.it_grade}"]
        if pf.inputs.ra is not None:
            need.append(f"Ra {chat._g(pf.inputs.ra)} µm")
        lines.append("The feature needs: " + ", ".join(need) + ".")
        lines += chat.method_facts(p.book, pf.feature_type, pf.rule_id, facts)
        if s.outsourced_by_default:
            lines.append(f"{cap(lower(s.operation_name))} is outsourced by its method.")
        ops = [st.operation for st in p.book.steps_for(pf.rule_id)] if pf.rule_id else []
        for r in p.book.rules_for(pf.feature_type):
            ops += [st.operation for st in p.book.steps_for(r.rule_id)]
        ops = list(dict.fromkeys(ops))
        caps = await self.repo.capabilities(ops)
        shown = [
            chat.capability_text(p.book.operation_types[o].name, caps[o]) for o in ops if o in caps
        ]
        if shown:
            lines.append("What each process can hold (tooling data, process capability):")
            lines += shown
        cannot = ["Changing the method is not part of this version: the chat only explains it."]
        return self._answer(p, ask, answer=lines, facts=lines, cannot_answer=cannot)

    # ── vetting a candidate ──────────────────────────────────────────────────
    async def _attrs(self, p: _Plan, codes) -> None:
        missing = sorted({c for c in codes if c and c not in p.attrs})
        if missing:
            p.attrs.update(await self.repo.tool_attributes(missing))
            for c in missing:
                p.attrs.setdefault(c, chat.NO_ATTRS)

    def _size_ok(
        self, p: _Plan, step: PlanStep, new: tuple[str | None, str | None]
    ) -> tuple[tuple[str, str] | None, chat.SizeAllowance]:
        """The finishing-step allowance (chat.finish_size_allowance) of the new tools on the
        step: (insert code, its type's name) whose "size not checked" passes, or None."""
        now = (step.tool and step.tool.tool_code, step.partner and step.partner.tool_code)
        a = chat.finish_size_allowance(step.operation, now, new, p.attrs)
        return ((a.code, p.book.type_name(a.tool_type)) if a.code else None), a

    async def _blocking(self, p: _Plan, step: PlanStep, option) -> list[str]:
        """The warnings the option raises on the step, checked as the accepted edit is (a
        dry run of the one edit), less those allowed: owned but busy, and on a finishing step
        a matching finishing insert's "size not checked" (chat.finish_size_allowance). When
        that one is what turns the option down, the reason says why it was not let through."""
        partner = option.partner.tool_code if option.partner else None
        key = (step.step_key, option.tool.tool_code, partner)
        if key not in p.checks:
            await self._attrs(p, [step.tool and step.tool.tool_code,
                                  step.partner and step.partner.tool_code, *key[1:]])  # fmt: skip
            if p.inputs is None:
                p.inputs = await self.plans.edit_inputs(p.doc, p.generated)
            edit = ChangeToolEdit(op="change_tool", step=step.step_key,
                                  tool_code=option.tool.tool_code, partner_code=partner)  # fmt: skip
            request = PlanEditRequest(
                version=p.row.version, expected_revision=p.row.revision, edits=[edit]
            )
            try:
                _, log = await self.plans._apply(
                    p.doc, p.generated, request, now_ist(), inputs=p.inputs
                )
                warnings = log[0].warnings_raised
            except AppError as exc:  # e.g. a tool made inactive since the search
                warnings = [exc.message]
            size_ok, allowance = self._size_ok(p, step, key[1:])
            found = chat.blocking(warnings, key[1:], p.doc.shop_code, size_ok)
            insert = chat.turning_insert(key[1:], p.attrs)
            if (
                found
                and insert
                and cut_kind(step.operation) == "finish"
                and is_size_not_checked(
                    found[0], p.book.type_name(p.attrs[insert].tool_type), insert
                )
            ):
                found[0] = f"{found[0].rstrip('.')} ({allowance.why})."
            p.checks[key] = found
            p.counts["checks"] += 1
        return p.checks[key]

    async def _pick(self, p: _Plan, step: PlanStep, options, statuses, keep=None):
        """The first option (by `statuses`, then the search's order) that keep() takes, is
        not the step's tool now, keeps its holder's hand and raises no warning but owned and
        busy (agreed 25 Dec 2026). At most CHECKS_PER_STEP options are checked. Returns the
        option (or None) and the options turned down, with why."""
        await self._attrs(p, [step.tool and step.tool.tool_code,
                              step.partner and step.partner.tool_code,
                              *(c for o in options
                                for c in (o.tool.tool_code, o.partner and o.partner.tool_code))])  # fmt: skip
        turned: list[tuple[object, str]] = []
        checked = 0
        for status in statuses:
            for o in options:
                if o.status != status or (keep is not None and not keep(o)):
                    continue
                if chat.edit_for(step, o) is None:
                    continue
                if not chat.same_hand(step, o, p.attrs):
                    turned.append((o, chat.hand_text(step, o, p.attrs)))
                    continue
                if checked == CHECKS_PER_STEP:
                    turned.append((None, f"only the first {CHECKS_PER_STEP} were checked"))
                    return None, turned
                checked += 1
                if blocking := await self._blocking(p, step, o):
                    turned.append((o, blocking[0]))
                    continue
                return o, turned
        return None, turned

    @staticmethod
    def _turned_text(turned) -> str:
        shown = [
            f"{o.tool.tool_code}: {why.rstrip('.')}" if o is not None else why
            for o, why in turned[:3]
        ]
        more = f" (and {len(turned) - 3} more)" if len(turned) > 3 else ""
        return "; ".join(shown) + more

    # ── the questions that propose ───────────────────────────────────────────
    async def _owned_swap(
        self, p: _Plan, ask: ChatAsk, scope: list[PlanStep], wanted: str, statuses: tuple[str, ...]
    ) -> tuple[list[ChangeToolEdit], list[StepNote], list[PlanStep]]:
        """Steps whose status now is `wanted`: the first option of `statuses` (in order)."""
        edits, notes, hit = [], [], []
        for s in scope:
            now = p.status_now.get(s.step_key)
            if s.outsourced_by_default:
                if wanted == "outsource":
                    pf, _ = self._feature(p, s)
                    method = f" (“{pf.rule_description}”)" if pf.rule_description else ""
                    notes.append(chat.note(s, (
                        f"{cap(lower(s.operation_name))} is outsourced by its method{method}, "
                        "not for want of a tool. Changing the method is not part of this "
                        "version."
                    )))  # fmt: skip
                continue
            if not chat.changeable(s) or now != wanted:
                if ask.step_keys is not None and s.tool is None:
                    notes.append(chat.note(s, "No tool is chosen for this step: it needs review."))
                continue
            hit.append(s)
            found = await self._options(p, s)
            pick, turned = await self._pick(p, s, found.options, statuses)
            if pick is not None:
                edits.append(chat.edit_for(s, pick))
                continue
            if turned:
                owned = "owned tool" if wanted == "outsource" else "free tool"
                notes.append(chat.note(s, (
                    f"No {owned} can be proposed for this step: every one that fits is turned "
                    f"down ({self._turned_text(turned)})."
                )))  # fmt: skip
                continue
            if found.problems:
                notes.append(
                    chat.note(s, "No tool search was possible: " + " ".join(found.problems))
                )
                continue
            types = "; ".join(lower(n) for n in found.tool_type_names) or "none"
            size = f", size {chat._g(found.size_mm)} mm" if found.size_mm is not None else ""
            if wanted == "outsource":
                notes.append(chat.note(s, (
                    f"No tool the shop owns fits this step (searched: {types}{size}). Outsource "
                    "it, or send a tool request for it."
                )))  # fmt: skip
            else:
                notes.append(chat.note(s, (
                    f"No free tool fits this step now (searched: {types}{size}). It waits for "
                    f"{s.tool.tool_code} to be free."
                )))  # fmt: skip
        return edits, notes, hit

    async def _q_avoid_outsourcing(self, p, ask, scope) -> ChatAnswer:
        edits, notes, hit = await self._owned_swap(p, ask, scope, "outsource", ("ready", "waiting"))
        proposal, dropped = await self._proposal(p, ask, edits)
        n = len(proposal.edits) if proposal else 0 if p.locked is None else len(edits)
        if not hit:
            answer = ["No step uses a tool the shop does not own."]
        else:
            answer = [
                f"{chat.steps_text(len(hit))} a tool the shop does not own.",
                (
                    f"An owned tool can be proposed for {chat.of_them(n, len(hit))}: one that "
                    "is free now where there is one, else one that is owned but not free now "
                    "(the step then waits for it)."
                    if n
                    else "No owned tool can be proposed for any of them."
                ),
            ]
        return self._answer(
            p, ask, answer=answer, facts=answer, step_notes=notes + dropped, proposal=proposal,
            cannot_answer=self._locked_line(p) if edits else [],
        )  # fmt: skip

    async def _q_avoid_waiting(self, p, ask, scope) -> ChatAnswer:
        edits, notes, hit = await self._owned_swap(p, ask, scope, "waiting", ("ready",))
        proposal, dropped = await self._proposal(p, ask, edits)
        n = len(proposal.edits) if proposal else 0 if p.locked is None else len(edits)
        if not hit:
            answer = ["No step uses a tool that is owned but not free now."]
        else:
            answer = [
                f"{chat.steps_text(len(hit))} a tool that is owned but not free now.",
                f"A tool that is free now can be proposed for {chat.of_them(n, len(hit))}."
                if n
                else "No tool that is free now can be proposed for any of them.",
            ]
        return self._answer(
            p, ask, answer=answer, facts=answer, step_notes=notes + dropped, proposal=proposal,
            cannot_answer=self._locked_line(p) if edits else [],
        )  # fmt: skip

    async def _q_prefer(self, p, ask, scope) -> ChatAnswer:
        pref = ask.prefer
        steps = [s for s in scope if chat.changeable(s)]
        found = {s.step_key: await self._options(p, s) for s in steps}
        await self._attrs(p, [c for s in steps for c in (s.tool.tool_code,)] + [
            o.tool.tool_code for f in found.values() for o in f.options
        ])  # fmt: skip
        edits, notes, have = [], [], 0
        for s in steps:
            if chat.has_preference(pref, s.tool, p.attrs):
                have += 1
                continue
            # owned tools only (agreed 25 Dec 2026), never a worse status than now
            statuses = tuple(
                st
                for st in ("ready", "waiting")
                if st in chat.no_worse(p.status_now.get(s.step_key))
            )
            pick, turned = await self._pick(
                p, s, found[s.step_key].options, statuses,
                keep=lambda o: chat.has_preference(pref, o.tool, p.attrs),
            )  # fmt: skip
            if pick is not None:
                edits.append(chat.edit_for(s, pick))
                continue
            why = f": {self._turned_text(turned)}" if turned else ""
            notes.append(chat.note(s, (
                f"No {chat.PREFERENCE_NOUNS[pref]} the shop owns can be proposed for this step "
                f"without a worse status ({s.tool.tool_code}: "
                f"{chat.attribute_text(pref, s.tool, p.attrs)}){why}."
            )))  # fmt: skip
        proposal, dropped = await self._proposal(p, ask, edits)
        n = len(proposal.edits) if proposal else 0 if p.locked is None else len(edits)
        meaning = {
            "generic": "Generic standard tools: the catalogue's generic tools (not a vendor's).",
            "vendor": "Vendor catalogue tools: tools from a maker's catalogue.",
            "carbide": "Carbide: the catalogue lists the tool's substrate as cemented carbide "
            "(HM or HM-UNCOATED).",
            "coated": "Coated: the catalogue lists a coating for the tool (not one that says "
            "uncoated).",
            "first_choice": (
                f"First choice: the catalogue rates the tool first choice for material group "
                f"{p.doc.iso_group}."
                if p.doc.iso_group
                else "The material group is not known, so no tool is rated for it."
            ),
        }[pref]
        answer = [
            meaning,
            (
                "Only the step's tool is checked, not its holder or insert. Only tools the shop "
                "owns are proposed, never with a worse status than the step has now."
            ),
            (
                f"Steps with a tool in the shop: {len(steps)}; with it already: {have}; can have "
                f"it: {n}."
            ),
        ]
        return self._answer(
            p, ask, answer=answer, facts=answer, step_notes=notes + dropped, proposal=proposal,
            cannot_answer=self._locked_line(p) if edits else [],
        )  # fmt: skip

    async def _q_fewer_tools(self, p, ask, scope) -> ChatAnswer:
        steps = [s for s in scope if chat.changeable(s)]
        keys = {s.step_key for s in steps}

        def assigned(s: PlanStep) -> chat.Assigned:
            return chat.Assigned(
                s.tool.tool_code,
                s.partner.tool_code if s.partner else None,
                p.status_now.get(s.step_key) or "outsource",
            )

        fixed = [assigned(s) for s in p.doc.steps if s.tool is not None and s.step_key not in keys]
        current = {s.step_key: assigned(s) for s in steps}
        used = {a.tool for a in [*fixed, *current.values()]}
        options = {}
        for s in steps:  # only tools other steps use, each vetted as any proposal is
            found = (await self._options(p, s)).options
            fits = [
                o for o in found
                if o.tool.tool_code in used and o.tool.tool_code != s.tool.tool_code
                and o.status in chat.no_worse(current[s.step_key].status)
            ]  # fmt: skip
            await self._attrs(p, [s.tool.tool_code, s.partner and s.partner.tool_code,
                                  *(c for o in fits for c in (o.tool.tool_code,
                                                              o.partner and o.partner.tool_code))])  # fmt: skip
            vetted = []
            for o in fits[:CHECKS_PER_STEP]:
                if chat.same_hand(s, o, p.attrs) and not await self._blocking(p, s, o):
                    vetted.append(o)
            options[s.step_key] = vetted
        picks = chat.fewer_tools(fixed, current, options)
        by_key = {s.step_key: s for s in steps}
        edits = [e for k, o in picks.items() if (e := chat.edit_for(by_key[k], o)) is not None]
        edits.sort(key=lambda e: find_step(p.doc, e.step))
        before = len(chat.tool_codes(p.doc.steps))
        proposal, dropped = await self._proposal(p, ask, edits)
        if proposal is not None and proposal.distinct_tools_after >= before:
            proposal = None  # what is left after dropping does not make the count smaller
        if proposal is None and (not edits or p.locked is None):
            answer = [
                f"The plan uses {before} different tools (with holders and inserts).",
                (
                    "No step can take a tool another step already uses without a worse status "
                    "or a warning, so the count cannot be made smaller."
                ),
            ]
        else:
            after = proposal.distinct_tools_after if proposal else before
            answer = [
                f"The plan uses {before} different tools (with holders and inserts).",
                (
                    f"Using tools that other steps already use brings it to {after}, never with a "
                    "worse status."
                ),
            ]
        answer.append("This is a count of tools, not a time or cost estimate.")
        return self._answer(
            p, ask, answer=answer, facts=answer, proposal=proposal, step_notes=dropped,
            cannot_answer=self._locked_line(p) if edits else [],
        )  # fmt: skip

    async def _q_faster(self, p, ask, scope) -> ChatAnswer:
        lines = chat.counts(p.doc)
        answer = [
            *lines,
            (
                "These are counts, not times. A plan with fewer setups or tools is not always "
                "faster."
            ),
        ]
        return self._answer(
            p, ask, answer=answer, facts=lines, cannot_answer=[chat.NO_TIME],
            suggested_questions=["fewer_tools"],
        )  # fmt: skip

    async def _q_cheaper(self, p, ask, scope) -> ChatAnswer:
        outsourced = [
            s
            for s in p.doc.steps
            if chat.changeable(s) and p.status_now.get(s.step_key) == "outsource"
        ]
        facts = [
            f"{chat.steps_text(len(outsourced))} a tool the shop does not own."
            if outsourced
            else "No step uses a tool the shop does not own."
        ]
        answer = [
            *facts,
            (
                "The chat can instead put tools the shop already owns on those steps (Avoid "
                "outsourcing). That does not mean they cost less."
            ),
        ]
        return self._answer(
            p, ask, answer=answer, facts=facts, cannot_answer=[chat.NO_COST],
            suggested_questions=["avoid_outsourcing", "avoid_waiting"],
        )  # fmt: skip

    async def _q_use_tool(self, p, ask, scope) -> ChatAnswer:
        """Phase F5b: one tool for one step, named by the user (or picked by code for the
        assistant). Only a tool the step's tool matching finds, that keeps the holder's hand
        and raises no warning but owned and busy; the table shows its status."""
        s, code = scope[0], ask.tool_code
        no = f"step {s.step_no}"

        def answer(lines, proposal=None, notes=(), cannot=()):
            return self._answer(p, ask, answer=lines, facts=lines, proposal=proposal,
                                step_notes=list(notes), cannot_answer=list(cannot))  # fmt: skip

        if not chat.changeable(s):
            why = ("it is outsourced by its method" if s.outsourced_by_default
                   else "it has no tool" if s.tool is None else "it is a manual review step")  # fmt: skip
            return answer([f"{cap(no)} has no tool to replace: {why}."])
        found = await self._options(p, s)
        hits = [o for o in found.options if o.tool.tool_code == code]
        if not hits:
            return answer([(
                f"{code} is not among the tools the plan's tool matching finds for {no}, so "
                "the chat cannot propose it."
            )])  # fmt: skip
        if any(chat.edit_for(s, o) is None for o in hits):
            return answer([f"{cap(no)} already uses {code}."])
        await self._attrs(p, [s.tool.tool_code, s.partner and s.partner.tool_code,
                              *(c for o in hits for c in (code, o.partner and o.partner.tool_code))])  # fmt: skip
        same = [o for o in hits if chat.same_hand(s, o, p.attrs)]
        if not same:
            why = chat.hand_text(s, hits[0], p.attrs)
            return answer([f"{code} cannot be proposed for {no}: {why}."])
        first_why = None
        for o in same[:CHECKS_PER_STEP]:  # the same tool with another partner, in order
            if not (blocking := await self._blocking(p, s, o)):
                break
            first_why = first_why or blocking[0]
        else:
            return answer([f"{code} cannot be proposed for {no}: {first_why.rstrip('.')}."])
        rank = found.options.index(o) + 1
        holder = f" with {o.partner.tool_code}" if o.partner else ""
        rating = chat.RATING_WORDS.get(o.tool.suitability, o.tool.suitability)
        lines = [
            (
                f"{code} ({o.tool.name}){holder} is number {rank} of the {len(found.options)} "
                f"tools the plan's tool matching finds for {no}, best first; rated {rating}."
            ),
            f"Its status in the shop now: {chat.STATUS_WORDS[o.status]}.",
        ]
        proposal, dropped = await self._proposal(p, ask, [chat.edit_for(s, o)])
        return answer(lines, proposal, dropped, self._locked_line(p))

    async def _q_not_answerable(self, p, ask, scope) -> ChatAnswer:
        text = chat.REFUSALS[ask.topic]
        return self._answer(p, ask, answer=[text], cannot_answer=[text])

    # ── accept ───────────────────────────────────────────────────────────────
    async def accept(
        self, drawing_id: uuid.UUID, request: ChatAccept, user_name: str
    ) -> ChatAccepted:
        """Within CHAT_TIME_LIMIT_S for building the proposal again, and as long again for
        saving it (the save waits for the drawing's row lock): 504 CHAT_TIMEOUT, nothing saved
        (the save is one transaction)."""
        started = time.monotonic()
        try:
            async with asyncio.timeout(2 * CHAT_TIME_LIMIT_S):
                done = await self._accept(drawing_id, request, user_name)
        except TimeoutError:
            logger.warning(
                "plan chat accept timed out",
                extra={"drawing_id": str(drawing_id), "version": request.version},
            )
            raise AppError(
                504,
                "CHAT_TIMEOUT",
                f"Accepting took longer than {2 * CHAT_TIME_LIMIT_S} s and was stopped; nothing "
                "was saved",
                {"drawing_id": str(drawing_id), "version": request.version},
            ) from None
        logger.info(
            "plan chat proposal accepted",
            extra={
                "drawing_id": str(drawing_id),
                "version": done.plan.version,
                "revision": done.plan.revision,
                "edits": done.edits_applied,
                "duration_ms": round((time.monotonic() - started) * 1000),
            },
        )
        return done

    async def _accept(
        self, drawing_id: uuid.UUID, request: ChatAccept, user_name: str
    ) -> ChatAccepted:
        ask = ChatAsk.model_validate(request.model_dump(include=set(ChatAsk.model_fields)))
        if ask.question not in PROPOSING:
            raise AppError(
                422,
                "NOTHING_TO_ACCEPT",
                f"Question {ask.question} makes no proposal",
                {"question": ask.question},
            )
        answer = await self.ask(drawing_id, ask, word=False)  # accepting is never worded
        proposal = answer.proposal
        if proposal is None or proposal.proposal_id != request.proposal_id:
            raise AppError(
                409,
                "PROPOSAL_CHANGED",
                "The plan or the shop has changed since the proposal was made: ask again"
                if proposal is not None or not answer.cannot_answer
                else answer.cannot_answer[0],
                {
                    "proposal_id": proposal.proposal_id if proposal else None,
                    "version": answer.version,
                    "revision": answer.revision,
                },
            )
        if request.expected_revision != proposal.revision:
            raise AppError(
                409,
                "STALE_REVISION",
                f"Plan version {proposal.version} is at revision {proposal.revision}, you sent "
                f"{request.expected_revision}",
                {"version": proposal.version, "revision": proposal.revision},
            )
        words = (request.request_text or "").strip() or _label(ask)
        note = f"from chat: {words}"
        plan = await self.plans.edit(
            drawing_id,
            PlanEditRequest(
                version=proposal.version,
                expected_revision=proposal.revision,
                edits=proposal.edits,
            ),
            user_name=user_name,
            note=note,
        )
        return ChatAccepted(
            plan=plan, edits_applied=len(proposal.edits), rows=proposal.rows, note=note
        )
