"""
Module 4, Phase F3: the model words the chat's answer from the facts the code computed.

Agreed 25 Dec 2026 (all recommendations and five additions):
- English only; on both chat endpoints; the user's message is never sent to the wording model;
- the model is sent only what the code answered: the question, the answer, the facts, what
  the chat cannot answer, the step notes and the proposal's rows. Its wording is shown
  alongside the code's answer, never in place of it (the checks cannot catch a reversed
  meaning or a fact put on the wrong step). The proposal's table is never worded;
- the wording is checked before it is shown: every tool code and every number in it must be
  in what it was sent (a number word may also be a word it was sent, and any sign it was
  sent passes the English check); no word of cost, price, time, speed or feed, and no claim that
  something was saved, applied, approved or changed, except in a sentence copied word for
  word from what it was sent; English letters only; at most MAX_SENTENCES sentences;
- one call (PLAN_CHAT_GEMINI_MODEL, temperature 0) within WORDING_TIME_LIMIT_S, no retry. A
  failed check, a model error, a rate limit or a time-out gives no wording; the answer says
  which, and the log has the error's type and status code, never a text.
"""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from app.core.logging import get_logger
from app.schemas.process_plan_chat import ChatAnswer
from app.services.process_plan.chat_reading import (
    ModelFailure,
    ReadingFailed,
    model_failure,
    reading_model,
)

logger = get_logger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "chat_wording.md"
PROMPT_VERSION = "3"  # 2: no reason the JSON does not give; 3: 2 to 4 sentences, main point only, a glossary (25 Dec 2026). Bump whenever prompts/chat_wording.md changes; logged with each wording
WORDING_TIME_LIMIT_S = 8
WORDING_GUARD_S = 0  # word() stops the call at WORDING_TIME_LIMIT_S, on our side
# The deadline sent to Google with the request (the SDK's X-Server-Timeout header). Not 8 s:
# all 30 calls of the first live check (25 Dec 2026) with an 8 s deadline got HTTP 400, while
# F2's 15 s calls worked. The 8 s limit is kept by word(), which cancels the call.
WORDING_SERVER_DEADLINE_S = 10
TEMPERATURE = 0.0
MAX_SENTENCES = 6
MAX_CHARS = 900


class ChatWording(BaseModel):
    """The wording model's structured output."""

    text: str = Field(description="The answer in plain English, at most six sentences")


class WordingFailed(ReadingFailed):
    """The model's reply could not be used (empty, or not the schema): not_read."""


Worder = Callable[[dict], Awaitable[str]]

# ── what the model is sent ───────────────────────────────────────────────────
NOTHING_CHANGED = "Nothing is changed until you accept the proposal."
STATUS_WORDS = {"ready": "ready", "waiting": "waiting (owned, none free now)",
                "outsource": "outsource (the shop does not own it)"}  # fmt: skip


def row_lines(answer: ChatAnswer) -> list[str]:
    """The proposal's rows in words, as the table has them."""
    if answer.proposal is None:
        return []
    out = []
    for r in answer.proposal.rows:
        old = " + ".join(c for c in (r.old_tool, r.old_partner) if c) or "no tool"
        new = " + ".join(c for c in (r.new_tool, r.new_partner) if c)
        feature = f", for {r.feature_label}" if r.feature_label else ""
        line = (
            f"Proposed for step {r.step_no} ({r.operation_name}{feature}): now {old}, "
            f"status {STATUS_WORDS.get(r.old_status, r.old_status)}; proposed {new}, status "
            f"{STATUS_WORDS.get(r.new_status, r.new_status)}."
        )
        if r.warnings:
            line += " Its warnings: " + " ".join(r.warnings)
        out.append(line)
    out.append(NOTHING_CHANGED)
    if answer.proposal.creates_version:
        out.append(
            f"Accepting the proposal creates version {answer.proposal.creates_version} as a "
            "draft; the approved version is not changed."
        )
    return out


def source(label: str, answer: ChatAnswer) -> dict:
    """Everything the model is sent: only what the code answered."""
    facts = [f for f in answer.facts if f not in answer.answer]
    return {
        "question": label,
        "answer": answer.answer,
        "more_facts": facts,
        "cannot_answer": answer.cannot_answer,
        "step_notes": [f"Step {n.step_no}: {n.text}" for n in answer.step_notes],
        "proposal": row_lines(answer),
    }


def source_lines(src: dict) -> list[str]:
    return [src["question"]] + [
        line
        for k in ("answer", "more_facts", "cannot_answer", "step_notes", "proposal")
        for line in src[k]
    ]


# ── the checks ───────────────────────────────────────────────────────────────
# A tool code: capitals and digits in parts joined by "-" (and "." inside a part), with at
# least one letter and one "-" (INS-CNMG120412-R-P25, EM-HM-2F-08.00, TAP-SF-M6).
# A "." belongs to a code only between letters or digits (08.00), never at its end: a full
# stop after a code is the sentence's (F4 review, 25 Dec 2026: "HM-UNCOATED." was read as an
# unknown code).
CODE = re.compile(
    r"(?<![\w.-])(?=[A-Z0-9.]*[A-Z])[A-Z0-9]+(?:\.[A-Z0-9]+)*(?:-[A-Z0-9]+(?:\.[A-Z0-9]+)*)+"
)
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
}  # fmt: skip
# words the wording may use only in a sentence copied from what it was sent
FORBIDDEN = re.compile(
    r"\b(cost|costs|costly|price|prices|priced|pricing|cheap|cheaper|cheapest|expensive|"
    r"money|rupees?|rs|inr|budget|time|times|timing|minutes?|mins?|hours?|hrs?|seconds|"
    r"faster|fastest|quicker|quickest|slower|speeds?|rpm|feeds?|feedrate|cycle|life|wear|"
    r"saved|applied|approved|accepted|changed|updated|replaced|done|completed)\b"
    r"|[₹$€£]",
    re.IGNORECASE,
)
ALLOWED_SIGNS = set("Øø°µ±×–—‘’“”…")


def _num(n: str) -> str:
    """0.40 → 0.4, 51.0 → 51, 1,5 → 1.5 (the same number written two ways)."""
    n = n.replace(",", ".")
    return n.rstrip("0").rstrip(".") if "." in n else n.lstrip("0") or "0"


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def _norm(s: str) -> str:
    return " ".join(s.split()).strip().rstrip(".").lower()


@dataclass(frozen=True)
class Problem:
    """A failed check: its kind, and the code, number or word that failed it (never a text)."""

    kind: str  # tool_code / number / forbidden_word / not_english / too_long / empty
    token: str | None = None


def numbers_of(lines: Iterable[str]) -> set[str]:
    out = set()
    for line in lines:
        out |= {_num(n) for n in NUMBER.findall(CODE.sub(" ", line))}
    return out


def check(text: str, lines: list[str]) -> list[Problem]:
    """The wording against what it was sent (see the module's docstring)."""
    text = text.strip()
    if not text:
        return [Problem("empty")]
    problems: list[Problem] = []
    sentences = _sentences(text)
    if len(sentences) > MAX_SENTENCES or len(text) > MAX_CHARS:
        problems.append(Problem("too_long", str(len(sentences))))
    sent = set("".join(lines))  # a sign copied from what it was sent (e.g. "·") passes
    if bad := sorted({c for c in text if ord(c) > 0x7E and c not in ALLOWED_SIGNS | sent}):
        problems.append(Problem("not_english", "".join(bad)[:10]))
    joined = "\n".join(lines)
    codes = set(CODE.findall(joined))
    for code in dict.fromkeys(CODE.findall(text)):
        if code not in codes:
            problems.append(Problem("tool_code", code))
    known = numbers_of(lines)
    for n in dict.fromkeys(_num(n) for n in NUMBER.findall(CODE.sub(" ", text))):
        if n not in known:
            problems.append(Problem("number", n))
    sent_words = {w.lower() for w in re.findall(r"[A-Za-z]+", joined)}
    for word in dict.fromkeys(w.lower() for w in re.findall(r"[A-Za-z]+", text)):
        # a number word passes as a digit it was sent, or as a word it was sent ("not one")
        if word in NUMBER_WORDS and NUMBER_WORDS[word] not in known and word not in sent_words:
            problems.append(Problem("number", word))
    copied = {_norm(s) for line in lines for s in _sentences(line)}
    for s in sentences:
        if (m := FORBIDDEN.search(s)) and _norm(s) not in copied:
            problems.append(Problem("forbidden_word", m.group(0).lower()))
    return problems


# ── the call ─────────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def load_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


async def gemini_word(src: dict) -> str:
    """One Gemini call, no retry (word() stops it at WORDING_TIME_LIMIT_S). Raises on any
    failure."""
    from app.core.gemini import get_gemini_client
    from app.services.extraction import gemini_extractor

    model = reading_model()
    response = await get_gemini_client().aio.models.generate_content(
        model=model,
        contents=["WHAT THE CODE ANSWERED (JSON):\n" + json.dumps(src, ensure_ascii=False)],
        config=gemini_extractor._config(
            WORDING_SERVER_DEADLINE_S, load_prompt(), ChatWording, TEMPERATURE
        ),
    )
    gemini_extractor._log_usage(model, response, "plan_chat_wording")
    if not response.text:
        raise WordingFailed("empty reply")
    try:
        return ChatWording.model_validate_json(response.text).text
    except ValidationError:
        raise WordingFailed("reply fails the schema") from None


def get_plan_chat_wording() -> Worder:
    """FastAPI dependency (overridden in tests)."""
    return gemini_word


@dataclass(frozen=True)
class Worded:
    text: str | None
    status: str  # worded / checks_failed / model_busy / model_unavailable / not_read
    problems: list[Problem]
    failure: ModelFailure | None


async def word(worder: Worder, label: str, answer: ChatAnswer) -> Worded:
    """The checked wording of the answer, or why there is none."""
    src = source(label, answer)
    try:
        async with asyncio.timeout(WORDING_TIME_LIMIT_S + WORDING_GUARD_S):
            text = await worder(src)
    except Exception as exc:  # noqa: BLE001 (model errors, bad replies, time-out: no wording)
        failure = model_failure(exc)
        return Worded(None, failure.reason, [], failure)
    if problems := check(text, source_lines(src)):
        return Worded(None, "checks_failed", problems, None)
    return Worded(" ".join(text.split()), "worded", [], None)


WORDING_NOTES = {
    "checks_failed": "The model's wording did not pass the checks, so only the answer as the "
    "code built it is shown.",
    "model_busy": "The model that words answers is busy just now (rate limited or overloaded), "
    "so only the answer as the code built it is shown.",
    "model_unavailable": "The model that words answers could not be reached just now, so only "
    "the answer as the code built it is shown.",
    "not_read": "The model's wording could not be used, so only the answer as the code built "
    "it is shown.",
}
