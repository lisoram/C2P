"""
One message to the assistant, on the shared core (its limits: 3 model calls a message, 4
lookups a call). A page gives its lookups and the item ids of what is on screen.
"""

import logging
import uuid
from functools import lru_cache
from pathlib import Path

from app.core.config import settings
from app.schemas.assistant import HISTORY_CHARS, AssistantReply, AssistantRequest
from app.services.assistant import core
from app.services.assistant.core import Lookup
from app.services.drawing_assistant.checks import checker
from app.services.drawing_assistant.propose import Shown, propose_lookup
from app.services.drawing_assistant.verification import Draft, known_ids, verification_lookups

logger = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompt.md"
PROMPT_VERSION = "3"  # bump whenever prompt.md changes; logged with each message


@lru_cache(maxsize=1)
def load_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


async def converse(
    model: core.Model,
    message: str,
    lookups: list[Lookup],
    known_ids: set[str],
    history: list[tuple[str, str]] | None = None,
) -> core.Outcome:
    """Changes nothing: the lookups only read."""
    return await core.converse(model, load_prompt(), message, lookups, checker(known_ids), history)


NOTES = {
    "checks_failed": "The assistant's reply did not pass the checks, so the facts it looked up "
    "are shown instead.",
    "no_answer": "The assistant could not finish its answer, so the facts it looked up are "
    "shown instead.",
    "not_read": "The assistant's reply could not be used. Please try again.",
    "model_busy": "The assistant is busy just now. Please try again in a minute.",
    "model_unavailable": "The assistant can't be reached just now. Please try again in a minute.",
}
SHORT_LINES = 5


def history_of(request: AssistantRequest) -> list[tuple[str, str]]:
    """The earlier exchanges, oldest first, the oldest left out beyond HISTORY_CHARS."""
    turns = [(t.user, t.reply) for t in request.history]
    while turns and sum(len(u) + len(r) for u, r in turns) > HISTORY_CHARS:
        turns.pop(0)
    return turns


async def answer_verification(
    model: core.Model, drawing_id: uuid.UUID, draft: Draft, request: AssistantRequest
) -> AssistantReply:
    """One message about the draft on screen. Changes nothing. Logged without any text."""
    lookups = verification_lookups(draft) + [
        propose_lookup(draft.doc, confirmed=draft.confirmed, revision=request.revision,
                       message=request.message)  # fmt: skip
    ]
    history = history_of(request)
    outcome = await converse(model, request.message, lookups, known_ids(draft.doc), history)
    logger.info(
        "verification assistant answered",
        extra={
            "drawing_id": str(drawing_id),
            "revision": request.revision,
            "message_length": len(request.message),
            "history_turns": len(history),
            "model": settings.GEMINI_MODEL,
            "prompt_version": PROMPT_VERSION,
            **outcome.log(),
        },
    )
    shown = next((x for x in reversed(outcome.payloads) if isinstance(x, Shown)), None)
    facts = list(dict.fromkeys(f.text for f in outcome.facts))
    if not facts:  # e.g. "There is no item d9 in this data."
        facts = [f.text for f in outcome.told if not f.text.startswith(core.INTERNAL)]
    answered = outcome.status == "answered"
    short = []
    if not answered and shown is None:
        short = facts[:SHORT_LINES]
        if len(facts) > SHORT_LINES:
            short.append(f"\u2026 and {len(facts) - SHORT_LINES} more (Show details).")
    return AssistantReply(
        status=outcome.status,
        reply=outcome.text,
        note=None if answered else NOTES[outcome.status],
        looked_up=[u.label for u in outcome.used if u.error is None],
        facts=facts,
        short=short,
        code_lines=shown.lines if shown else [],
        proposal=shown.proposal if shown else None,
    )


def get_drawing_assistant_model() -> core.Model:
    """FastAPI dependency (overridden in tests)."""
    from app.services.assistant.gemini import gemini_model

    return gemini_model(settings.GEMINI_MODEL, "drawing_assistant")
