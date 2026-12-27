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
from dataclasses import dataclass, field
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
PROMPT_VERSION = "7"  # bump whenever prompts/assistant.md changes; logged with each message
OPTIONS_SHOWN = 5  # alternatives a tool_options lookup returns, at most
SHORT_LINES = 5  # facts in the short form shown when there is no reply
DIFFERENCES_SHOWN = 4  # how an alternative differs from the tool now: at most this many points

PLAN_QUESTIONS = [
    "avoid_outsourcing",
    "avoid_waiting",
    "prefer",
    "fewer_tools",
    "faster",
    "cheaper",
]
PREFERENCES = ["generic", "vendor", "carbide", "coated", "first_choice"]
# answered by code's own lines (F5d, 27 Dec 2026: the model dropped the counts)
COUNTED_QUESTIONS = {"prefer", "cheaper", "faster"}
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


# A sentence may name a step the plan does not have only to say that it has none, and with no
# tool or status in it (F5c review, 25 Dec 2026): "This plan has no step 999", "Step 999 does
# not exist".
NO_SUCH_STEP = (
    r"(?:\bno(?:\s+such)?\s+step\s+{n}\b"
    r"|\bstep\s+{n}\s+(?:does\s+not|doesn['’]t|is\s+not|isn['’]t)\s+(?:exist|in\b|part\b)"
    r"|\b(?:is\s+not|isn['’]t|does\s+not\s+have|doesn['’]t\s+have|has\s+no|have\s+no)"
    r"\s+(?:a\s+|any\s+)?step\s+{n}\b)"
)


def unknown_steps(text: str, step_nos) -> list[core.Problem]:
    known = {f"step {n}" for n in step_nos}
    problems = []
    for s in core.sentences(text):
        for a in sorted(anchors_in(s) - known):
            n = a.split()[1]
            says_none = re.search(NO_SUCH_STEP.format(n=n), s, re.IGNORECASE) is not None
            if not says_none or items_in(s):
                problems.append(core.Problem("no_such_step", a))
    return problems


@dataclass(frozen=True)
class View:
    """What the checks need of the plan: its step numbers and each step's tools now."""

    nos: list[int]
    tools: dict[str, set[str]]


def view_of(p: _Plan) -> View:
    return View(
        [s.step_no for s in p.doc.steps],
        {anchor(s): {c for c in (s.tool and s.tool.tool_code,
                                 s.partner and s.partner.tool_code) if c}
         for s in p.doc.steps},
    )  # fmt: skip


# A step "uses" only its tool now: never a tool that is only proposed or only an alternative
# (F5c review, 25 Dec 2026). A claim is a code after "uses / use / is using / will use / is
# changed to" (not after can, could, would, may, might, should, to, not), a code before "is
# used", or "the tool of step N is <code>". It must hold for every step it is about: the steps
# named before the verb (or after "is used"), else those the sentence is about.
CODE_RE = chat_wording.CODE.pattern
USE_CLAIM = re.compile(
    r"(?i:\b(?:uses|use|is\s+using|are\s+using|will\s+use|(?:has\s+been|is|was)\s+changed\s+to"
    r"|changes\s+to))\s+(?i:(?:the\s+|a\s+)?(?:same\s+)?(?:tool\s+)?)(" + CODE_RE + ")"
)
USED_CLAIM = re.compile(
    "(" + CODE_RE + r")\s+(?i:(?:is|are)\s+(?:now\s+|currently\s+|already\s+)?used)\b"
)
TOOL_OF_CLAIM = re.compile(
    r"(?i:\btool\s+(?:of|for|on|in)\s+)((?i:steps?)\s+\d+(?:\s*(?:,|and|&)\s*\d+)*)"
    r"\s+(?i:is\s+(?:now\s+)?)(" + CODE_RE + ")"
)
NOT_A_CLAIM = {"can", "could", "would", "may", "might", "should", "must", "to", "not",
               "cannot", "can't", "couldn't", "wouldn't", "if"}  # fmt: skip


def tool_claims(text: str, view: View) -> list[core.Problem]:
    problems = []
    last: set[str] = set()
    for s in core.sentences(text):
        named = anchors_in(s) or last
        last = named
        refs = [(m.start(), m.end(), anchors_in(m.group(0))) for m in STEP_REF.finditer(s)]
        codes = [m.start() for m in chat_wording.CODE.finditer(s)]
        claims: list[tuple[str, set[str]]] = []
        for m in USE_CLAIM.finditer(s):
            before = [w.strip(",;:").lower() for w in s[: m.start()].split()[-2:]]
            if any(w in NOT_A_CLAIM for w in before):
                continue
            since = max((c for c in codes if c < m.start()), default=-1)
            subject = set().union(*(a for a0, a1, a in refs if a0 > since and a1 <= m.start()))
            claims.append((m.group(1), subject or named))
        for m in USED_CLAIM.finditer(s):
            until = min((c for c in codes if c > m.start(1)), default=len(s))
            subject = set().union(*(a for a0, _, a in refs if m.end() <= a0 < until))
            claims.append((m.group(1), subject or named))
        for m in TOOL_OF_CLAIM.finditer(s):
            claims.append((m.group(2), anchors_in(m.group(1))))
        for code, about in claims:
            if about:
                bad = sorted(a for a in about if code not in view.tools.get(a, set()))
                if bad:
                    problems.append(core.Problem("not_current", f"{code} @ {', '.join(bad)}"))
            elif not any(code in t for t in view.tools.values()):
                problems.append(core.Problem("not_current", code))
    return problems


# No reply may say that steps can be merged or combined unless it copies a fact that says so,
# or says that they cannot (F5c review, 25 Dec 2026: the rules never merge steps).
MERGE = re.compile(r"\b(merg\w*|combin\w*|consolidat\w*|join(?:ed|s|ing)?)\b", re.IGNORECASE)
NEGATION = re.compile(r"\b(no|not|none|nothing|never|cannot|neither|nor)\b|n['’]t\b", re.IGNORECASE)


def merge_claims(text: str, facts: list[Fact]) -> list[core.Problem]:
    copied = {chat_wording._norm(x) for f in facts for x in core.sentences(f.text)}
    return [
        core.Problem("merge_claim", m.group(0).lower())
        for s in core.sentences(text)
        if (m := MERGE.search(s)) and not NEGATION.search(s) and chat_wording._norm(s) not in copied
    ]


# A status keeps its meaning (F5d, 27 Dec 2026: "status waiting, meaning owned and free now"
# passed the other checks): ready is owned and free now, waiting is owned with none free now,
# outsource is not owned. Judged only in a sentence (or a part of it, split at ";", ", while"
# and ", whereas") that gives one status, so that two steps' statuses are never mixed up.
STATUS_SAID = {
    "ready": re.compile(r"\bready\b", re.IGNORECASE),
    "waiting": re.compile(r"\bwaiting\b", re.IGNORECASE),
    "outsource": re.compile(
        r"\bstatus\s+(?:of\s+|is\s+)?(?:not\s+owned\s+\()?outsourced?\b|\b(?:is|are)\s+outsourced\b",
        re.IGNORECASE,
    ),
}
FREE = re.compile(r"\b(?:free|available)\b", re.IGNORECASE)
OWNED = re.compile(r"\bown(?:ed|s)?\b", re.IGNORECASE)
DENIES = {"no", "not", "none", "never", "nothing", "neither", "nor"}
SUPPOSES = {"a", "an", "another", "can", "could", "for", "if", "once", "until", "when"}


def _said(word: re.Pattern, clause: str) -> set[bool]:
    """How the clause says `word`: True (affirmed), False (denied); supposed uses ("until one
    is free", "a free tool", "could use an owned one") say neither."""
    out = set()
    for m in word.finditer(clause):
        before = {w.strip(",:()\"'").lower() for w in clause[: m.start()].split()[-4:]}
        if before & DENIES or any(w.endswith(("n't", "n’t")) for w in before):
            out.add(False)
        elif not before & SUPPOSES:
            out.add(True)
    return out


CLAUSE = re.compile(r";|,\s*(?=(?:while|whereas)\b)", re.IGNORECASE)


def status_meanings(text: str, facts: list[Fact]) -> list[core.Problem]:
    copied = {chat_wording._norm(x) for f in facts for x in core.sentences(f.text)}
    problems = []
    for s in core.sentences(text):
        if chat_wording._norm(s) in copied:
            continue
        for clause in CLAUSE.split(s):
            said = [k for k, r in STATUS_SAID.items() if True in _said(r, clause)]
            if len(said) != 1:
                continue
            free, owned = _said(FREE, clause), _said(OWNED, clause)
            wrong = {
                "ready": False in free or False in owned,
                "waiting": True in free or False in owned,
                "outsource": True in owned,
            }[said[0]]
            if wrong:
                problems.append(core.Problem("status_meaning", said[0]))
    return problems


# What cannot be answered is said by code, never in the model's words (F5d, 27 Dec 2026: every
# cost, time and speed question fell back because the model reworded the refusal). The model's
# sentences about a refused topic are left out before the checks and from the reply; one that
# names a tool or a status is about the plan, so it stays and is checked.
REFUSAL_TAG = "refusal:"
TOPIC_WORDS = {
    topic: re.compile(words, re.IGNORECASE)
    for topic, words in {
        "cost": r"\b(?:costs?|costly|price[sd]?|money|cheap\w*)\b",
        "tool_life": r"\b(?:life|lasts?|wear)\b",
        "machining_time": r"\b(?:time|long|minutes?|hours?|fast\w*|quick\w*)\b",
        "speed_feed": r"\b(?:speeds?|feeds?|rpm)\b",
        "machine": r"\b(?:machines?|lathe|vmc)\b",
        "tool_not_in_db": r"\b(?:catalogue|database|tool request)\b",
        "part_model": r"\bpart model\b",
        "approval": r"\bapprov\w*",
    }.items()
}


def refused_topics(facts: list[Fact]) -> set[str]:
    return {f.tag.removeprefix(REFUSAL_TAG) for f in facts
            if f.tag and f.tag.startswith(REFUSAL_TAG)}  # fmt: skip


def without_refusals(text: str, facts: list[Fact]) -> str:
    """The text without the sentences that word a refusal looked up in this message."""
    topics = refused_topics(facts)
    if not topics:
        return text
    return " ".join(
        s for s in core.sentences(text)
        if items_in(s) or not any(TOPIC_WORDS[t].search(s) for t in topics)
    )  # fmt: skip


def check(text: str, facts: list[Fact], view: View | None = None) -> list[core.Problem]:
    """The reply against this message's facts: the F3 checks, the pairing check and no merge
    claim; with the plan (view), also no claim about a step it does not have and no step said
    to use a tool it does not use now."""
    text = without_refusals(text, facts)
    if not text:
        return []
    lines = [f.text for f in facts]
    problems = [core.Problem(p.kind, p.token) for p in chat_wording.check(text, lines)]
    problems += core.pairing(text, facts, anchors_in, items_in, STATUSES)
    problems += merge_claims(text, facts)
    problems += status_meanings(text, facts)
    if view is not None:
        problems += unknown_steps(text, view.nos)
        problems += tool_claims(text, view)
    return problems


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


# A search for threads finds external threading and tapped holes alike (F5d, 27 Dec 2026: a
# "thread" search left out the tapping step, whose line says "tapping" and "tapped hole").
THREAD_SEARCH = re.compile(r"(?:thread(?:s|ed|ing)?|tap(?:s|ped|ping)?)(?: steps?| tools?)?")
THREAD_LINE = re.compile(r"\bthread|\btap(?:s|ped|ping)?\b", re.IGNORECASE)


def line_matches(words: str, line: str) -> bool:
    if THREAD_SEARCH.fullmatch(words):
        return THREAD_LINE.search(line) is not None
    return words in line.lower()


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


# Why a tool, apart from why the method (F5d, 27 Dec 2026: the model gave the method's reason as
# the reason for the tool). The order is the tool search's (tooling.rank_key and _candidates).
PICKED_BY_SEARCH = (
    "How the tool was picked (the method's reason is not the reason for the tool): the plan's "
    "tool search matches the step's size and material, then ranks by availability in the shop, "
    "tool type, generic before vendor and catalogue rating; some steps put size, bar reach or "
    "insert toughness first."
)
PICKED_BY_EDIT = "This tool was put on the step by an edit, not picked by the plan."


def how_picked(s: PlanStep) -> list[Fact]:
    if s.tool is None:
        return []
    return [Fact(PICKED_BY_EDIT if s.status_checked_at else PICKED_BY_SEARCH, anchor(s))]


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


@dataclass
class Shown:
    """What a lookup gives the screen besides facts: a proposal (its question and answer), or
    a complete list written by code (shown as it is, never worded by the model)."""

    ask: ChatAsk | None = None
    answer: ChatAnswer | None = None
    lines: list[str] = field(default_factory=list)
    # "review": the review items; "combine": the whole combine answer; "counts": the whole
    # answer to a preference, cheaper or faster question
    kind: str = "review"


def _v(x) -> str:
    if x is None:
        return "not listed"
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, (int, float)) or hasattr(x, "as_integer_ratio"):
        return chat._g(float(x))
    return str(x)


def differences(cur, cs: dict, alt, als: dict) -> list[str]:
    """How a tool differs from the step's tool now, from the catalogue data only."""
    rows = [
        ("type", lower(cur.type_name or cur.tool_type), lower(alt.type_name or alt.tool_type)),
        ("source", cs.get("origin"), als.get("origin")),
        ("substrate", cs.get("substrate_code"), als.get("substrate_code")),
        ("coating", cs.get("coating"), als.get("coating")),
        ("flutes", cs.get("nof"), als.get("nof")),
        ("depth up to", cs.get("depth_ratio_max"), als.get("depth_ratio_max")),
        ("usable length", cs.get("lu_mm"), als.get("lu_mm")),
        ("coolant through", cs.get("coolant_through"), als.get("coolant_through")),
        ("hole tolerance", cs.get("hole_tol_capability"), als.get("hole_tol_capability")),
    ]
    unit = {"depth up to": " × diameter", "usable length": " mm"}
    words = {"generic_standard": "generic standard", "vendor": "vendor catalogue"}
    out = []
    for label, a, b in rows:
        if a == b or (label in unit and (a is None or b is None) and a == b):
            continue
        fa, fb = (words.get(x, _v(x)) for x in (a, b))
        if label in unit:
            fa, fb = (f + unit[label] if f != "not listed" else f for f in (fa, fb))
        out.append(f"{label} {fb} (now {fa})")
    return out[:DIFFERENCES_SHOWN]


def numbered(items) -> list[tuple[str, object]]:
    """The review items as the screen numbers them: R1, R2, … in the plan's order."""
    return [(f"R{i}", item) for i, item in enumerate(items, 1)]


def span_of(nos: list[int]) -> str:
    if not nos:
        return "no steps"
    return f"step {nos[0]}" if len(nos) == 1 else f"steps {nos[0]} to {nos[-1]}"


def plan_lookups(svc: PlanChatService, p: _Plan, items=None) -> list[Lookup]:
    """items: the version's review items as the screen lists them (default: without the part
    model's newer version)."""
    version = p.row.version
    reviews = numbered(review_items(p.doc, None) if items is None else items)
    by_key = {s.step_key: s for s in p.doc.steps}

    def review_line(r: str, item) -> Fact:
        kind, _, ref = item.where.partition(":")
        s = by_key.get(ref) if kind == "step" else None
        return Fact(f"Review item {r} ({chat_where(p, item.where)}): {item.text}",
                    anchor(s) if s else None, r)  # fmt: skip

    async def plan_overview(args: dict) -> Found:
        d = p.doc
        group = f" (ISO group {d.iso_group})" if d.iso_group else ""
        facts = [
            Fact(f"Plan version {version} is {p.row.status}; shop {d.shop_code}; material "
                 f"{d.material_code or 'not known'}{group}."),
            Fact(f"It has {len(d.setups)} setups, {len(d.steps)} steps and "
                 f"{len(chat.tool_codes(d.steps))} different tools (with holders and inserts)."),
        ]  # fmt: skip
        facts.append(Fact("The setups, in the plan's order:"))
        for u in d.setups:
            nos = [s.step_no for s in d.steps if s.setup_no == u.number]
            facts.append(Fact(f"Setup {u.number}: {u.kind}, {u.label}; {span_of(nos)}."))
        facts.append(Fact(f"The plan lists {len(reviews)} review items"
                          + (f" (R1 to R{len(reviews)})." if reviews else ".")))  # fmt: skip
        for r, item in reviews:  # those about the whole plan or a setup (e.g. the setup order)
            if item.where.partition(":")[0] in ("plan", "setup", "part_model"):
                facts.append(review_line(r, item))
        if p.locked:
            facts.append(Fact(p.locked))
        return Found(facts)

    async def list_steps(args: dict) -> Found:
        words = (args.get("contains") or "").strip().lower()
        status = args.get("status")
        facts = []
        for s in p.doc.steps:
            line = step_line(p, s)
            if words and not line_matches(words, line):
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
        picked = how_picked(s) if question == "explain_step" else []
        return Found([Fact(step_line(p, s), anchor(s)), *answer_facts(answer, s), *picked])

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
        specs = await svc.repo.tool_specs(
            [s.tool.tool_code, *(o.tool.tool_code for o in found.options)]
        )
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
            diff = differences(s.tool, specs.get(s.tool.tool_code, {}), o.tool,
                               specs.get(o.tool.tool_code, {}))  # fmt: skip
            how = (f" How it differs from {s.tool.tool_code}: {'; '.join(diff)}." if diff else
                   f" The tool data lists no difference from {s.tool.tool_code} in type, source, "
                   "substrate, coating, flutes, depth, usable length, coolant or hole tolerance.")  # fmt: skip
            facts.append(Fact(
                f"Alternative {shown} for step {s.step_no}: {o.tool.tool_code} ({o.tool.name})"
                f"{holder}, status {status_words(o.status)}, rated {rating}.{how}", a,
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
        """Every review item; the screen shows the complete list as code writes it."""
        facts = [review_line(r, item) for r, item in reviews]
        if not facts:
            return Found([Fact("Nothing in this plan needs review.")])
        lines = [f"{r} ({chat_where(p, item.where)}): {item.text}" for r, item in reviews]
        return Found(facts, payload=Shown(lines=lines))

    async def review_item(args: dict) -> Found:
        m = re.fullmatch(r"\s*[Rr]?\s*(\d+)\s*", str(args.get("item", "")))
        n = int(m.group(1)) if m else 0
        if not 1 <= n <= len(reviews):
            raise AppError(404, "REVIEW_ITEM_NOT_FOUND",
                           f"This plan has review items R1 to R{len(reviews)}." if reviews
                           else "This plan has no review items.")  # fmt: skip
        r, item = reviews[n - 1]
        facts = [review_line(r, item)]
        kind, _, ref = item.where.partition(":")
        if kind == "step" and ref in by_key:
            facts.append(Fact(step_line(p, by_key[ref]), anchor(by_key[ref]), r))
        elif kind in ("feature", "features"):
            for fid in ref.split(","):
                steps = [s for s in p.doc.steps if fid in s.feature_ids]
                if steps:
                    listed = ", ".join(f"{s.step_no} ({lower(s.operation_name)})" for s in steps)
                    facts.append(Fact(f"The steps for {p.labels.get(fid, fid)}: {listed}.",
                                      anchor(steps[0]) if len(steps) == 1 else None, r))  # fmt: skip
        elif kind == "setup":
            nos = [s.step_no for s in p.doc.steps if str(s.setup_no) == ref]
            if nos:
                facts.append(Fact(f"Setup {ref} has {span_of(nos)}.", None, r))
        return Found(facts)

    async def combine_steps(args: dict) -> Found:
        """From the plan's data only, written by code as the whole answer: that the data has no
        rule for merging steps, the steps marked optional (each with its note), then the steps
        of one setup that use the same tool. Never a merge, never "can be combined"."""
        facts = [Fact(NO_MERGE_RULE)]
        for s in p.doc.steps:
            if s.optional:
                hint = s.hint or s.note
                facts.append(Fact(f"Step {s.step_no} is marked optional."
                                  + (f" Its note: {hint}" if hint else ""), anchor(s)))  # fmt: skip
        if not any(s.optional for s in p.doc.steps):
            facts.append(Fact("No step of this plan is marked optional."))
        groups: dict[tuple, list[PlanStep]] = {}
        for s in p.doc.steps:
            if s.tool is not None and s.setup_no is not None:
                key = (s.setup_no, s.tool.tool_code, s.partner.tool_code if s.partner else None)
                groups.setdefault(key, []).append(s)
        same = [g for g in groups.values() if len(g) > 1]
        for g in same:
            nos = [str(s.step_no) for s in g]
            tool = g[0].tool.tool_code + (f" with {g[0].partner.tool_code}" if g[0].partner else "")
            both = "both" if len(g) == 2 else "all"
            facts.append(Fact(f"Steps {', '.join(nos[:-1])} and {nos[-1]} are in setup "
                              f"{g[0].setup_no} and {both} use {tool}."))  # fmt: skip
        if not same:
            facts.append(Fact("No two steps in the same setup use the same tool."))
        return Found(facts, payload=Shown(lines=[f.text for f in facts], kind="combine"))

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
        shown = Shown(ask, answer) if answer.proposal else None
        if question in COUNTED_QUESTIONS:
            shown = shown or Shown()
            shown.lines = list(dict.fromkeys(answer.answer + answer.cannot_answer))
            shown.kind = "counts"
        return Found(answer_facts(answer, one), payload=shown)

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
        return Found(
            answer_facts(answer, s), payload=Shown(ask, answer) if answer.proposal else None
        )

    async def cannot_answer(args: dict) -> Found:
        topic = args.get("topic")
        if topic not in chat.REFUSALS:
            return Found(error=f"topic must be one of {', '.join(TOPICS)}")
        return Found([Fact(chat.REFUSALS[topic], tag=REFUSAL_TAG + topic)])

    step_only = {"type": "object", "properties": {"step": STEP_ARG}, "required": ["step"]}
    no_args = {"type": "object", "properties": {}}
    step_label = lambda args: f"step {args.get('step')}"
    return [
        Lookup("plan_overview", "The plan version: status, shop, material, the setups in order "
               "with their steps, step and tool counts, and the review items about the whole plan "
               "or a setup (e.g. that the setup order or datum faces are not in the data).",
               no_args, plan_overview, lambda a: "the plan"),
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
               f"most {OPTIONS_SHOWN}), best first, with status, rating and how each differs from "
               "the step's tool now (catalogue data).", step_only,
               tool_options, lambda a: f"other tools for step {a.get('step')}"),
        Lookup("review_items", "Every review item (R1, R2, …): what must be checked before the "
               "plan is approved. The screen shows the complete list itself.", no_args,
               review, lambda a: "the review items"),
        Lookup("review_item", "One review item by its number (R1, R2, …): its text, where it "
               "is and the steps it concerns.",
               {"type": "object", "properties": {"item": {"type": "string",
                                                          "description": "e.g. R5"}},
                "required": ["item"]},
               review_item, lambda a: f"review item {str(a.get('item', '')).upper()}"),
        Lookup("combine_steps", "For 'can steps be combined / left out': the steps marked "
               "optional with their notes, notes that name another step, and steps in one setup "
               "that use the same tool. Says whether the data has any rule for merging steps.",
               no_args, combine_steps, lambda a: "steps that share a tool or are optional"),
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
        latest = await self.chat.repo.latest_confirmed_part_model(drawing_id)
        items = review_items(p.doc, latest.version if latest else None)  # as the screen has them
        lookups = plan_lookups(self.chat, p, items)
        history = history_of(request)
        view = view_of(p)
        if self.model is None:
            outcome = core.Outcome("model_unavailable", None, [], [], [], [],
                                   core.Failure("model_unavailable", "NoModel"), 0)  # fmt: skip
        else:
            outcome = await core.converse(
                self.model,
                load_prompt(),
                request.message,
                lookups,
                lambda text, facts: check(text, facts, view),
                history,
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
        facts = list(outcome.facts)
        looked_up = [u.label for u in outcome.used if u.error is None]
        proposal = next((x for x in reversed(outcome.payloads)
                         if isinstance(x, Shown) and x.answer is not None), None)  # fmt: skip
        # asked about some review items by number: the full list is never shown
        items = sorted({f"R{n}" for n in re.findall(r"\b[Rr](\d+)\b", request.message)})
        listed = None if items else next((x for x in reversed(outcome.payloads) if isinstance(x, Shown)
                                          and x.lines and x.kind == "review"), None)  # fmt: skip
        combined = next((x for x in reversed(outcome.payloads)
                         if isinstance(x, Shown) and x.kind == "combine"), None)  # fmt: skip
        ask, answer = (proposal.ask, proposal.answer) if proposal else (None, None)
        code_lines = proposal_lines(answer) if answer else []
        if listed:
            code_lines += [f"The {len(listed.lines)} review items to check before approving:",
                           *listed.lines]  # fmt: skip
        if combined:
            code_lines += combined.lines
            listed = combined  # shown whole: no short form of the facts beside it

        refusals = list(dict.fromkeys(
            f.text for f in facts if f.tag and f.tag.startswith(REFUSAL_TAG)))  # fmt: skip
        counted = [line for x in outcome.payloads
                   if isinstance(x, Shown) and x.kind == "counts" for line in x.lines]  # fmt: skip
        if counted:  # code's lines are the whole answer, whatever became of the model's reply
            lines = list(dict.fromkeys([*counted, *code_lines, *refusals]))
            return ChatConversed(status="answered", looked_up=looked_up,
                                 facts=list(dict.fromkeys(f.text for f in facts)), ask=ask,
                                 answer=answer, code_lines=lines), False  # fmt: skip
        # nothing but refusals was looked up: code's sentences are the whole answer, whatever
        # became of the model's reply
        if refusals and len(refusals) == len({f.text for f in facts}) and not code_lines:
            return ChatConversed(status="answered", looked_up=looked_up,
                                 facts=refusals, code_lines=refusals), False  # fmt: skip

        if outcome.status == "answered":
            reply = without_code_sentences(without_refusals(outcome.text, facts))
            code_lines += refusals
            if listed and len(set(R_REF.findall(reply or ""))) >= 2:
                reply = None  # the list is written by code, complete
            if combined:
                reply = None  # the combine answer is written by code only
            return ChatConversed(reply=reply, status="answered", looked_up=looked_up,
                                 facts=[f.text for f in facts], ask=ask, answer=answer,
                                 code_lines=code_lines), False  # fmt: skip

        note = NOTES[outcome.status]
        fallback = False
        # asked about one review item or one step: only that is shown
        one = named_step(request.message, p)
        if items:
            kept = [f for f in facts if f.tag in items]
            if not kept:
                kept = await self._code_facts(lookups, "review_item", [{"item": r} for r in items])
                if kept:
                    looked_up = [f"review item {r}" for r in items]
                    fallback = True
            facts = kept
        elif one is not None and any(f.anchor == anchor(one) for f in facts):
            facts = [f for f in facts if f.anchor == anchor(one)]
        if outcome.status in ("model_busy", "model_unavailable") and not facts and one:
            facts = await self._code_facts(lookups, "explain_step", [{"step": one.step_no}])
            if facts:
                looked_up = [f"why step {one.step_no}"]
                note += f" Here is the plan's explanation of step {one.step_no}."
                fallback = True
        elif fallback and outcome.status in ("model_busy", "model_unavailable"):
            note += " Here is what the plan says about " + " and ".join(items) + "."
        texts = list(dict.fromkeys(f.text for f in facts))
        told = [f.text for f in outcome.told if not f.text.startswith(core.INTERNAL)]
        if not texts and told:  # e.g. "This plan has no step 999; …"
            texts = list(dict.fromkeys(told))
        if not texts and not code_lines and outcome.status in ("checks_failed", "no_answer"):
            nos = [s.step_no for s in p.doc.steps]
            example = nos[min(2, len(nos) - 1)] if nos else 10
            note = (f'I couldn\'t answer that. Try asking about one step, for example "which tool '
                    f'is used in step {example}?".')  # fmt: skip
        return ChatConversed(status=outcome.status, note=note, looked_up=looked_up, facts=texts,
                             short=[] if listed else short(texts), ask=ask, answer=answer,
                             code_lines=code_lines), fallback  # fmt: skip

    @staticmethod
    async def _code_facts(lookups, name: str, calls: list[dict]) -> list[Fact]:
        """Facts code looks up itself when the model gave none (the note is still shown)."""
        lk = next(x for x in lookups if x.name == name)
        out: list[Fact] = []
        for args in calls:
            try:
                out += (await lk.run(args)).facts
            except Exception as exc:  # noqa: BLE001
                logger.warning("plan assistant fallback failed",
                               extra={"lookup": name, "error_type": type(exc).__name__})  # fmt: skip
        return out


R_REF = re.compile(r"\bR\d+\b")
NO_MERGE_RULE = "The plan's data has no rule for merging steps."
NOTHING = chat_wording._norm(chat_wording.NOTHING_CHANGED)


def without_code_sentences(text: str | None) -> str | None:
    """The reply without "Nothing is changed until you accept the proposal.": code says it
    next to the proposal."""
    kept = [x for x in core.sentences(text or "") if chat_wording._norm(x) != NOTHING]
    return " ".join(kept) or None


def proposal_lines(answer: ChatAnswer) -> list[str]:
    """The proposal in words, written by code (F5c review, 25 Dec 2026: never by the model)."""
    rows = answer.proposal.rows

    def tools(a, b):
        return " + ".join(c for c in (a, b) if c) or "no tool"

    if len(rows) <= 3:
        parts = [f"step {r.step_no} from {tools(r.old_tool, r.old_partner)} to "
                 f"{tools(r.new_tool, r.new_partner)}" for r in rows]  # fmt: skip
        said = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + f" and {parts[-1]}"
        first = f"Proposed: change {said}."
    else:
        first = f"Proposed: change the tools of {len(rows)} steps, as the table shows."
    out = [first, "Nothing changes until you accept."]
    if answer.proposal.creates_version:
        out.append(f"Accepting creates draft v{answer.proposal.creates_version}; "
                   f"v{answer.proposal.version} is not changed.")  # fmt: skip
    return out


def get_plan_assistant_model() -> core.Model:
    """FastAPI dependency (overridden in tests): Gemini with the chat's model setting."""
    from app.services.assistant.gemini import gemini_model

    return gemini_model(chat_reading.reading_model(), "plan_assistant")
