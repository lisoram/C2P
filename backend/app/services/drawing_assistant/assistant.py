"""
One message to the assistant, on the shared core (its limits: 3 model calls a message, 4
lookups a call). A page gives its lookups and the item ids of what is on screen.
"""

import logging
import re
import uuid
from functools import lru_cache
from pathlib import Path

from app.core.config import settings
from app.schemas.assistant import (
    HISTORY_CHARS,
    AssistantReply,
    AssistantRequest,
    PartAssistantReply,
    PartAssistantRequest,
)
from app.services.assistant import core
from app.services.assistant.core import Lookup
from app.services.drawing_assistant import part_model
from app.services.drawing_assistant.checks import checker
from app.services.drawing_assistant.part_model import (
    PartData,
    done_by_hand,
    part_model_lookups,
)
from app.services.drawing_assistant.propose import Shown, propose_lookup
from app.services.drawing_assistant.verification import Draft, known_ids, verification_lookups

logger = logging.getLogger(__name__)

PROMPTS = Path(__file__).parent
PROMPT_VERSION = "5"  # bump whenever a prompt file changes; logged with each message


# a reply that sends the user towards a new version: the page name stays "Verify" in any language
NEW_VERSION = re.compile(r"verify page|regenerat|generat\w*\b[^.]*\bagain\b", re.IGNORECASE)


@lru_cache(maxsize=2)
def load_prompt(page: str) -> str:
    """The shared rules, then what is particular to the page."""
    return "\n".join(
        (PROMPTS / name).read_text(encoding="utf-8")
        for name in ("prompt.md", f"prompt_{page}.md")
    )


async def converse(
    model: core.Model,
    message: str,
    lookups: list[Lookup],
    known_ids: set[str],
    history: list[tuple[str, str]] | None = None,
    page: str = "verification",
) -> core.Outcome:
    """Changes nothing: the lookups only read."""
    return await core.converse(model, load_prompt(page), message, lookups,
                               checker(known_ids), history)  # fmt: skip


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
    """One message about the draft on screen. Changes nothing."""
    lookups = verification_lookups(draft) + [
        propose_lookup(draft.doc, confirmed=draft.confirmed, revision=request.revision,
                       message=request.message)  # fmt: skip
    ]
    fields = await _answer(model, "verification", drawing_id, lookups, known_ids(draft.doc), request)
    return AssistantReply(**fields)


async def answer_part_model(
    model: core.Model, drawing_id: uuid.UUID, data: PartData, request: PartAssistantRequest
) -> PartAssistantReply:
    """One message about the part model on screen. Changes nothing."""
    lookups = part_model_lookups(data) + [part_model.propose_lookup(data)]
    fields = await _answer(model, "part_model", drawing_id, lookups, part_model.known_ids(data),
                           request)  # fmt: skip
    return PartAssistantReply(**fields, warning=_regeneration_warning(data, fields))


def _regeneration_warning(data: PartData, fields: dict) -> str | None:
    """Said by code, so that it cannot be left out: hand edits are lost by regenerating."""
    reply = fields["reply"]
    # without a reply, a drawing value search is the sign of a wrong-value question
    if not (NEW_VERSION.search(reply) if reply else "drawing values" in fields["looked_up"]):
        return None
    edited = done_by_hand(data)
    if not edited:
        return None
    return ("Regenerating the part model would not keep what was done by hand: "
            f"{', '.join(edited)}.")  # fmt: skip


async def _answer(
    model: core.Model,
    page: str,
    drawing_id: uuid.UUID,
    lookups: list[Lookup],
    ids: set[str],
    request: AssistantRequest,
) -> dict:
    """The reply's fields. Logged without any text."""
    history = history_of(request)
    outcome = await converse(model, request.message, lookups, ids, history, page)
    logger.info(
        "drawing assistant answered",
        extra={
            "page": page,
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
    return dict(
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
