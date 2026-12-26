"""
One message to the assistant, on the shared core (its limits: 3 model calls a message, 4
lookups a call). A page gives its lookups and the item ids of what is on screen.
"""

from functools import lru_cache
from pathlib import Path

from app.services.assistant import core
from app.services.assistant.core import Lookup
from app.services.drawing_assistant.checks import checker

PROMPT_PATH = Path(__file__).parent / "prompt.md"
PROMPT_VERSION = "1"  # bump whenever prompt.md changes; logged with each message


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
