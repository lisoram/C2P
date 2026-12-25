"""
Module 4, Phase F5: the process plan's assistant (agreed 25 Dec 2026), on the shared core
(app/services/assistant/core.py).

The model answers free questions about one plan version, but every fact comes from the
lookups below, which code runs on the plan and the tooling database (each checks its
arguments: a step must exist in the version). Its reply is checked against this message's
lookups only (the history only tells it what the user means):
- the Phase F3 checks (tool codes and numbers it was given, no cost or time words unless
  copied, English, length): chat_wording.check;
- the pairing check: a tool or status in a sentence belongs to the step the sentence names,
  or, if it names none, could not belong to another step; a status named with a tool code is
  in one fact with it (core.pairing).
A reply that fails is not shown: the facts are, shortened by code. When the model is busy or
cannot be reached and the message names one step, code shows that step's explanation.

Nothing is changed here: a lookup may build a proposal through the chat's own questions
(PlanChatService.ask), which is accepted with chat/accept as before.
"""

import logging
import re
import time
import uuid
from functools import lru_cache
from pathlib import Path

from app.core.errors import AppError
from app.schemas.process_plan import PlanStep
from app.schemas.process_plan_chat import (
    HISTORY_CHARS,
    ChatAnswer,
    ChatAsk,
    ChatConverse,
    ChatConversed,
)
from app.services.assistant import core
from app.services.assistant.core import Fact, Found, Lookup
from app.services.process_plan import chat, chat_reading, chat_wording
from app.services.process_plan.chat_service import PlanChatService, _Plan
from app.services.process_plan.editing import review_items
from app.services.process_plan.wording import lower

logger = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "assistant.md"
PROMPT_VERSION = "3"  # bump whenever prompts/assistant.md changes; logged with each message
OPTIONS_SHOWN = 5  # alternatives a tool_options lookup returns, at most
SHORT_LINES = 5  # facts in the short form shown when there is no reply

PLAN_QUESTIONS = [
    "avoid_outsourcing",
    "avoid_waiting",
    "prefer",
    "fewer_tools",
    "faster",
    "cheaper",
]
PREFERENCES = ["generic", "vendor", "carbide", "coated", "first_choice"]
TOPICS = list(chat.REFUSALS)
STATUSES = ["ready", "waiting", "outsource", "needs_review"]


@lru_cache(maxsize=1)
def load_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


# ── the plan's checks ────────────────────────────────────────────────────────
STEP_REF = re.compile(r"\bsteps?\s+(\d+(?:\s*(?:,|and|or|&)\s*\d+)*)", re.IGNORECASE)
STATUS_WORD = re.compile(r"\b(ready|waiting|outsourced?|not owned|needs review)\b", re.IGNORECASE)
STATUS_OF = {"ready": "ready", "waiting": "waiting", "outsource": "outsource",
             "outsourced": "outsource", "not owned": "outsource", "needs review": "needs_review"}  # fmt: skip


def anchor(step: PlanStep) -> str:
    return f"step {step.step_no}"


def anchors_in(sentence: str) -> set[str]:
    return {
        f"step {n}" for m in STEP_REF.finditer(sentence) for n in re.findall(r"\d+", m.group(1))
    }


def items_in(text: str) -> set[str]:
    codes = set(chat_wording.CODE.findall(text))
    return codes | {STATUS_OF[m.group(1).lower()] for m in STATUS_WORD.finditer(text)}


def check(text: str, facts: list[Fact]) -> list[core.Problem]:
    lines = [f.text for f in facts]
    problems = [core.Problem(p.kind, p.token) for p in chat_wording.check(text, lines)]
    return problems + core.pairing(text, facts, anchors_in, items_in, STATUSES)


# ── the lookups ──────────────────────────────────────────────────────────────
STEP_ARG = {"type": "integer", "description": "The step number, as on the plan (10, 20, 30, …)"}


def _step(p: _Plan, args: dict) -> PlanStep:
    try:
        n = int(args.get("step"))
    except (TypeError, ValueError):
        raise AppError(422, "BAD_STEP", "Give the step number (10, 20, 30, …).") from None
    for s in p.doc.steps:
        if s.step_no == n:
            return s
    nos = [s.step_no for s in p.doc.steps]
    raise AppError(
        404, "STEP_NOT_FOUND",
        f"This plan has no step {n}; its steps are numbered {nos[0]} to {nos[-1]}." if nos
        else "This plan has no steps.",
    )  # fmt: skip


def _label(p: _Plan, s: PlanStep) -> str:
    return p.labels.get(s.feature_ids[0], s.feature_ids[0])


def status_words(status: str | None) -> str:
    return chat.STATUS_WORDS.get(status, status) if status else "not known"


def step_line(p: _Plan, s: PlanStep) -> str:
    tool = (
        f"tool {s.tool.tool_code} ({s.tool.name})"
        + (f" + {s.partner.tool_code} ({s.partner.name})" if s.partner else "")
        if s.tool
        else "no tool chosen"
    )
    status = status_words(p.status_now.get(s.step_key) or s.status)
    return (
        f"Step {s.step_no}: {lower(s.operation_name)}, for {_label(p, s)}; {tool}; status {status}."
    )


def answer_facts(answer: ChatAnswer, one: PlanStep | None = None) -> list[Fact]:
    """A chat answer as facts: its lines (about `one` step if it is about one; otherwise
    about the one step a line names, if it names one), the steps not changed, the proposal's
    rows (each about its step) and what cannot be answered."""

    def where(line: str) -> str | None:
        if one is not None:
            return anchor(one)
        named = anchors_in(line)
        return next(iter(named)) if len(named) == 1 else None

    facts = [Fact(line, where(line)) for line in dict.fromkeys(answer.answer + answer.facts)]
    facts += [Fact(f"Step {n.step_no}: {n.text}", f"step {n.step_no}") for n in answer.step_notes]
    if answer.proposal is not None:
        rows = chat_wording.row_lines(answer)
        for r, line in zip(answer.proposal.rows, rows, strict=False):
            facts.append(Fact(line, f"step {r.step_no}"))
        facts += [Fact(line) for line in rows[len(answer.proposal.rows) :]]
    facts += [Fact(line, where(line)) for line in answer.cannot_answer if line not in answer.answer]
    return facts


def plan_lookups(svc: PlanChatService, p: _Plan) -> list[Lookup]:
    version = p.row.version

    async def plan_overview(args: dict) -> Found:
        d = p.doc
        group = f" (ISO group {d.iso_group})" if d.iso_group else ""
        facts = [
            Fact(f"Plan version {version} is {p.row.status}; shop {d.shop_code}; material "
                 f"{d.material_code or 'not known'}{group}."),
            Fact(f"It has {len(d.setups)} setups, {len(d.steps)} steps and "
                 f"{len(chat.tool_codes(d.steps))} different tools (with holders and inserts)."),
        ]  # fmt: skip
        for u in d.setups:
            nos = [s.step_no for s in d.steps if s.setup_no == u.number]
            span = f"steps {nos[0]} to {nos[-1]}" if nos else "no steps"
            facts.append(Fact(f"Setup {u.number}: {u.kind}, {u.label}; {span}."))
        n = len(review_items(d, None))
        facts.append(Fact(f"The plan lists {n} review items."))
        if p.locked:
            facts.append(Fact(p.locked))
        return Found(facts)

    async def list_steps(args: dict) -> Found:
        words = (args.get("contains") or "").strip().lower()
        status = args.get("status")
        facts = []
        for s in p.doc.steps:
            line = step_line(p, s)
            if words and words not in line.lower():
                continue
            if status and (p.status_now.get(s.step_key) or s.status) != status:
                continue
            facts.append(Fact(line, anchor(s)))
        if not facts:
            facts = [Fact("No step of this plan matches.")]
        return Found(facts)

    async def get_step(args: dict) -> Found:
        s = _step(p, args)
        a = anchor(s)
        setup = next((u for u in p.doc.setups if u.number == s.setup_no), None)
        facts = [Fact(step_line(p, s), a)]  # the tool with its status, in one fact
        if setup:
            facts.append(Fact(f"Step {s.step_no} is in setup {s.setup_no} ({setup.kind}, "
                              f"{setup.label}).", a))  # fmt: skip
        facts += [Fact(line, a) for line in chat.tool_facts(s, p.doc.iso_group,
                                                           p.status_now.get(s.step_key))]  # fmt: skip
        if s.tolerance:
            facts.append(Fact(f"Tolerance to check on step {s.step_no}: {s.tolerance}.", a))
        for text in (s.note, s.hint):
            if text:
                facts.append(Fact(f"Note on step {s.step_no}: {text}", a))
        if s.optional:
            facts.append(Fact(f"Step {s.step_no} is optional.", a))
        if s.review_reason:
            facts.append(Fact(f"Step {s.step_no} needs review: {s.review_reason}", a))
        facts += [Fact(f"Warning on the tool of step {s.step_no}: {w}", a) for w in s.tool_warnings]
        return Found(facts)

    async def explain(question: str, args: dict) -> Found:
        s = _step(p, args)
        ask = ChatAsk(version=version, question=question, step_keys=[s.step_key])
        answer = await getattr(svc, f"_q_{question}")(p, ask, [s])
        # first the step's tool with its status in one fact (the answer has them apart)
        return Found([Fact(step_line(p, s), anchor(s)), *answer_facts(answer, s)])

    async def explain_step(args: dict) -> Found:
        return await explain("explain_step", args)

    async def explain_method(args: dict) -> Found:
        return await explain("explain_method", args)

    async def tool_options(args: dict) -> Found:
        s = _step(p, args)
        a = anchor(s)
        if (fixed := not_replaceable(s)) is not None:
            return Found([Fact(fixed, a)])
        found = await svc._options(p, s)
        now = f"{s.tool.tool_code} ({s.tool.name})" + (
            f" + {s.partner.tool_code}" if s.partner else ""
        )
        facts = [Fact(f"Step {s.step_no} uses {now} now, status "
                      f"{status_words(p.status_now.get(s.step_key) or s.status)}.", a)]  # fmt: skip
        current = (s.tool.tool_code, s.partner.tool_code if s.partner else None)
        shown = 0
        for o in found.options:
            if shown == OPTIONS_SHOWN:
                break
            pair = (o.tool.tool_code, o.partner.tool_code if o.partner else None)
            if pair == current:
                continue
            shown += 1
            holder = f" + {o.partner.tool_code} ({o.partner.name})" if o.partner else ""
            rating = chat.RATING_WORDS.get(o.tool.suitability, o.tool.suitability)
            facts.append(Fact(
                f"Alternative {shown} for step {s.step_no}: {o.tool.tool_code} ({o.tool.name})"
                f"{holder}, status {status_words(o.status)}, rated {rating}.", a,
            ))  # fmt: skip
        if shown == 0:
            facts.append(Fact(
                f"The tool matching finds no other tool for step {s.step_no}."
                + (" " + " ".join(found.problems) if found.problems else ""), a,
            ))  # fmt: skip
        else:
            facts.append(Fact(f"The tool matching lists them best first for step {s.step_no}.", a))
        return Found(facts)

    async def review(args: dict) -> Found:
        by_key = {s.step_key: s for s in p.doc.steps}
        facts = []
        for item in review_items(p.doc, None):
            kind, _, ref = item.where.partition(":")
            s = by_key.get(ref) if kind == "step" else None
            facts.append(Fact(f"To review ({chat_where(p, item.where)}): {item.text}",
                              anchor(s) if s else None))  # fmt: skip
        return Found(facts or [Fact("Nothing in this plan needs review.")])

    async def plan_question(args: dict) -> Found:
        question = args.get("question")
        if question not in PLAN_QUESTIONS:
            return Found(error=f"question must be one of {', '.join(PLAN_QUESTIONS)}")
        one = _step(p, args) if args.get("step") is not None else None
        try:
            ask = ChatAsk(
                version=version, question=question,
                prefer=args.get("prefer") if question == "prefer" else None,
                step_keys=[one.step_key] if one and question in {"avoid_outsourcing", "avoid_waiting",
                                                                 "prefer", "fewer_tools"} else None,
            )  # fmt: skip
        except ValueError:
            return Found(error="prefer needs one of " + ", ".join(PREFERENCES))
        answer = await svc.ask(p.drawing_id, ask, word=False)
        return Found(answer_facts(answer, one), payload=(ask, answer) if answer.proposal else None)

    async def propose_tool(args: dict) -> Found:
        """F5b: a proposal of one tool for one step: the tool named (it must be in the step's
        tool matching), or, with none named, the first one the shop owns with no worse status
        than now (as the chat's prefer question picks). Accepted with chat/accept."""
        s = _step(p, args)
        a = anchor(s)
        if (fixed := not_replaceable(s)) is not None:
            return Found([Fact(fixed, a)])
        code = str(args.get("tool_code") or "").strip() or None
        if code is None:
            found = await svc._options(p, s)
            now = p.status_now.get(s.step_key)
            statuses = tuple(st for st in ("ready", "waiting") if st in chat.no_worse(now))
            pick, turned = await svc._pick(p, s, found.options, statuses)
            if pick is None:
                why = f" ({svc._turned_text(turned)})" if turned else ""
                return Found([Fact(
                    f"No other tool the shop owns can be proposed for step {s.step_no} without "
                    f"a worse status than now ({status_words(now)}){why}.", a,
                )])  # fmt: skip
            code = pick.tool.tool_code
        if len(code) > 80:
            return Found(error="tool_code is too long")
        ask = ChatAsk(version=version, question="use_tool", step_keys=[s.step_key], tool_code=code)
        answer = await svc.ask(p.drawing_id, ask, word=False)
        return Found(answer_facts(answer, s), payload=(ask, answer) if answer.proposal else None)

    async def cannot_answer(args: dict) -> Found:
        topic = args.get("topic")
        if topic not in chat.REFUSALS:
            return Found(error=f"topic must be one of {', '.join(TOPICS)}")
        return Found([Fact(chat.REFUSALS[topic])])

    step_only = {"type": "object", "properties": {"step": STEP_ARG}, "required": ["step"]}
    no_args = {"type": "object", "properties": {}}
    step_label = lambda args: f"step {args.get('step')}"
    return [
        Lookup("plan_overview", "The plan version: status, shop, material, setups, step and "
               "tool counts, review items count.", no_args, plan_overview,
               lambda a: "the plan"),
        Lookup("list_steps", "Every step (or those whose operation, feature, tool code or tool "
               "name contains `contains`, or with status `status`): number, operation, feature, "
               "tool and status.",
               {"type": "object", "properties": {
                   "contains": {"type": "string", "description": "Words to look for"},
                   "status": {"type": "string", "enum": STATUSES}}},
               list_steps, lambda a: "the steps"),
        Lookup("get_step", "One step: operation, feature, setup, tool and holder with its "
               "rating and status now, tolerance to check, notes, warnings.", step_only,
               get_step, step_label),
        Lookup("explain_step", "Why the step is there and why its tool: the method, why it "
               "applies, the tool, its status and its place in the tool search.", step_only,
               explain_step, lambda a: f"why step {a.get('step')}"),
        Lookup("explain_method", "Why the step's method (process) was chosen and what each "
               "process can hold.", step_only, explain_method,
               lambda a: f"the method of step {a.get('step')}"),
        Lookup("tool_options", f"Other tools for the step from the plan's tool matching (at "
               f"most {OPTIONS_SHOWN}), best first, with status and rating.", step_only,
               tool_options, lambda a: f"other tools for step {a.get('step')}"),
        Lookup("review_items", "What must be reviewed before the plan is approved.", no_args,
               review, lambda a: "the review items"),
        Lookup("plan_question", "The chat's questions about the whole plan (or one step): "
               "avoid_outsourcing, avoid_waiting (tools not free now), prefer (a kind of tool), "
               "fewer_tools, faster, cheaper. A question that can change tools returns a "
               "proposal the user may accept.",
               {"type": "object", "properties": {
                   "question": {"type": "string", "enum": PLAN_QUESTIONS},
                   "prefer": {"type": "string", "enum": PREFERENCES,
                              "description": "With question prefer only"},
                   "step": {**STEP_ARG, "description": "Only this step (optional)"}},
                "required": ["question"]},
               plan_question, lambda a: a.get("question", "").replace("_", " ")
               + (f" {a['prefer']}" if a.get("prefer") else "")
               + (f" for step {a['step']}" if a.get("step") is not None else "")),
        Lookup("cannot_answer", "What the plan's data cannot answer, and why: cost, tool "
               "life, machining time, speeds and feeds, machines, tools not in the database, "
               "changing the part model, approving.",
               {"type": "object", "properties": {"topic": {"type": "string", "enum": TOPICS}},
                "required": ["topic"]},
               cannot_answer, lambda a: f"what cannot be answered ({a.get('topic')})"),
        Lookup("propose_tool", "Propose one tool for one step, for the user to accept: "
               "tool_code if the user names one (it must be one the step's tool matching finds; "
               "see tool_options), otherwise the best tool the shop owns with no worse status "
               "than now. Returns the proposal or why there is none.",
               {"type": "object", "properties": {
                   "step": STEP_ARG,
                   "tool_code": {"type": "string",
                                 "description": "The tool code the user wants (optional)"}},
                "required": ["step"]},
               propose_tool, lambda a: (f"{a['tool_code']} for step {a.get('step')}"
                                        if a.get("tool_code") else f"a tool for step {a.get('step')}")),
    ]  # fmt: skip


def not_replaceable(s: PlanStep) -> str | None:
    """Why the step's tool cannot be changed by the chat; None: it can."""
    if chat.changeable(s):
        return None
    why = ("it is outsourced by its method" if s.outsourced_by_default
           else "it has no tool" if s.tool is None else "it is a manual review step")  # fmt: skip
    return f"Step {s.step_no} has no tool to replace: {why}."


def history_of(request: ChatConverse) -> list[tuple[str, str]]:
    """The earlier exchanges, oldest first, at most HISTORY_CHARS together: the oldest are
    left out first."""
    turns = [(t.user, t.reply) for t in request.history]
    while turns and sum(len(u) + len(r) for u, r in turns) > HISTORY_CHARS:
        turns.pop(0)
    return turns


def chat_where(p: _Plan, where: str) -> str:
    kind, _, ref = where.partition(":")
    if kind in ("feature", "features"):
        return ", ".join(p.labels.get(f, f) for f in ref.split(","))
    if kind == "setup":
        return f"setup {ref}"
    if kind == "step":
        s = next((s for s in p.doc.steps if s.step_key == ref), None)
        return f"step {s.step_no}" if s else ref
    return {"plan": "the plan", "part_model": "the part model", "edit": "the plan's edits"}.get(
        kind, where
    )


# ── no reply: what is shown instead ──────────────────────────────────────────
NOTES = {
    "checks_failed": "The assistant's reply did not pass the checks, so the facts it looked up "
    "are shown instead.",
    "no_answer": "The assistant could not finish its answer, so the facts it looked up are "
    "shown instead.",
    "not_read": "The assistant's reply could not be used. Please try again.",
    "model_busy": "The assistant is busy just now. Please try again in a minute.",
    "model_unavailable": "The assistant can't be reached just now. Please try again in a minute.",
}
LEFT_OUT = ("Not used:", "Of the tools the search finds", "What each process can hold")


def short(facts: list[str]) -> list[str]:
    kept = [f for f in dict.fromkeys(facts) if not f.startswith(LEFT_OUT)]
    out = kept[:SHORT_LINES]
    if len(kept) > SHORT_LINES:
        out.append(f"… and {len(kept) - SHORT_LINES} more (Show details).")
    return out


def named_step(message: str, p: _Plan) -> PlanStep | None:
    """The one step the message names by its number, if exactly one."""
    nos = {int(n) for n in re.findall(r"\b\d+\b", message)}
    hits = [s for s in p.doc.steps if s.step_no in nos]
    return hits[0] if len(hits) == 1 else None


# ── the service ──────────────────────────────────────────────────────────────
class PlanAssistant:
    def __init__(self, chat_service: PlanChatService, model: core.Model | None) -> None:
        self.chat = chat_service
        self.model = model

    async def converse(self, drawing_id: uuid.UUID, request: ChatConverse) -> ChatConversed:
        """One message. Changes nothing. Logged without any text: its length, the lookups,
        the outcome, the failed checks (kind and token) or the error type and status code."""
        started = time.monotonic()
        p = await self.chat._plan(drawing_id, request.version)  # 404 for an unknown version
        lookups = plan_lookups(self.chat, p)
        history = history_of(request)
        if self.model is None:
            outcome = core.Outcome("model_unavailable", None, [], [], [], [],
                                   core.Failure("model_unavailable", "NoModel"), 0)  # fmt: skip
        else:
            outcome = await core.converse(
                self.model, load_prompt(), request.message, lookups, check, history
            )
        result, fallback = await self._result(p, request, outcome, lookups)
        logger.info(
            "plan assistant answered",
            extra={
                "drawing_id": str(drawing_id),
                "version": request.version,
                "message_length": len(request.message),
                "history_turns": len(history),
                "history_left_out": len(request.history) - len(history),
                **outcome.log(),
                "fallback_step": fallback,
                "model": chat_reading.reading_model(),
                "prompt_version": PROMPT_VERSION,
                "total_ms": round((time.monotonic() - started) * 1000),
            },
        )
        return result

    async def _result(self, p: _Plan, request: ChatConverse, outcome: core.Outcome, lookups):
        facts = [f.text for f in outcome.facts]
        looked_up = [u.label for u in outcome.used if u.error is None]
        shown = next((pl for pl in reversed(outcome.payloads) if pl[1].proposal), None)
        ask, answer = shown if shown else (None, None)
        if outcome.status == "answered":
            return ChatConversed(reply=outcome.text, status="answered", looked_up=looked_up,
                                 facts=facts, ask=ask, answer=answer), False  # fmt: skip
        note = NOTES[outcome.status]
        fallback = False
        if outcome.status in ("model_busy", "model_unavailable") and not facts:
            s = named_step(request.message, p)
            explain = next(lk for lk in lookups if lk.name == "explain_step")
            try:
                found = await explain.run({"step": s.step_no}) if s is not None else None
            except Exception as exc:  # noqa: BLE001 (the note is still shown)
                logger.warning("plan assistant fallback failed",
                               extra={"error_type": type(exc).__name__})  # fmt: skip
                found = None
            if found is not None:  # code alone: that step's explanation
                facts = [f.text for f in found.facts]
                looked_up = [f"why step {s.step_no}"]
                note += f" Here is the plan's explanation of step {s.step_no}."
                fallback = True
        told = [f.text for f in outcome.told if not f.text.startswith(core.INTERNAL)]
        if not facts and told:  # e.g. "This plan has no step 999; …"
            facts = list(dict.fromkeys(told))
        if not facts and outcome.status in ("checks_failed", "no_answer"):
            nos = [s.step_no for s in p.doc.steps]
            example = nos[min(2, len(nos) - 1)] if nos else 10
            note = (f'I couldn\'t answer that. Try asking about one step, for example "which tool '
                    f'is used in step {example}?".')  # fmt: skip
        return ChatConversed(status=outcome.status, note=note, looked_up=looked_up, facts=facts,
                             short=short(facts), ask=ask, answer=answer), fallback  # fmt: skip


def get_plan_assistant_model() -> core.Model:
    """FastAPI dependency (overridden in tests): Gemini with the chat's model setting."""
    from app.services.assistant.gemini import gemini_model

    return gemini_model(chat_reading.reading_model(), "plan_assistant")
