"""
The graph's nodes. The draft loader and the model call are passed in, so tests
(and other bots) can swap the data source and the model.
"""

import copy
import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Awaitable, Callable, TypedDict

import jsonpatch
import jsonpointer
from pydantic import ValidationError

from app.agents.verification_bot.convert import ConversionError, item_keys, to_patch
from app.agents.verification_bot.schemas import BotInterpretation
from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.schemas.extraction import LIST_SECTIONS, ExtractionResult
from app.services.extraction import gemini_extractor
from app.services.verification.patching import apply_operations

logger = get_logger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompt.md"
NOT_UNDERSTOOD = ("I couldn't turn that into a change. Which item and field should change, "
                  "and to what?")

DraftLoader = Callable[[], Awaitable[dict]]
Interpreter = Callable[[str, dict], Awaitable[BotInterpretation]]


class BotState(TypedDict, total=False):
    instruction: str
    revision: int
    draft: dict
    interpretation: BotInterpretation
    operations: list[dict]  # validated, with ids filled in
    question: str           # set -> the result is clarification_needed
    changes: list[dict]


# ── the Gemini call ──────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def load_prompt() -> str:
    """The prompt file plus the item schemas, taken from the extraction schema itself."""
    schema = ExtractionResult.model_json_schema()
    items = {}
    for section in LIST_SECTIONS:
        ref = schema["properties"][section]["items"]["$ref"]
        item = copy.deepcopy(schema["$defs"][ref.rsplit("/", 1)[-1]])
        item["properties"].pop("id", None)  # the backend assigns ids
        item["required"] = [f for f in item.get("required", []) if f != "id"]
        items[section] = item
    return (PROMPT_PATH.read_text(encoding="utf-8")
            + "\n## Item schemas, per section\n"
            + json.dumps(items, ensure_ascii=False, separators=(",", ":")))


def describe_draft(draft: dict) -> str:
    """One line per item with its section and item_id. No paths or indexes."""
    lines = []
    for section in LIST_SECTIONS:
        items = draft.get(section) or []
        if not items:
            lines.append(f"section={section}  (empty)")
        for key, item in zip(item_keys(section, items), items):
            shown = {k: v for k, v in item.items() if k not in ("id", "box_2d")}
            lines.append(f"section={section}  item_id={key}  "
                         f"{json.dumps(shown, ensure_ascii=False)}")
    return "\n".join(lines)


def _log_failure(message: str, raw_output: str | None, **extra) -> None:
    logger.warning(message, extra={**extra, "raw_output": (raw_output or "")[:4000]})


async def gemini_interpret(instruction: str, draft: dict) -> BotInterpretation:
    """Raises ModelError if Gemini can't be reached."""
    response, _ = await gemini_extractor.generate(
        [f"CURRENT DRAFT:\n{describe_draft(draft)}", f"INSTRUCTION:\n{instruction}"],
        deadline=time.monotonic() + settings.BOT_TIMEOUT_S,
        system_prompt=load_prompt(),
        schema=BotInterpretation,
        purpose="verification_bot",
    )
    try:
        return BotInterpretation.model_validate_json(response.text).with_raw_output(response.text)
    except ValidationError as exc:
        _log_failure("Bot reply does not match its schema", response.text, error=str(exc)[:500])
        return BotInterpretation(status="clarification_needed", question=NOT_UNDERSTOOD)


def get_bot_interpreter() -> Interpreter:
    """FastAPI dependency (overridden in tests)."""
    return gemini_interpret


# ── nodes ────────────────────────────────────────────────────────────────────
def make_load_draft(load: DraftLoader):
    async def load_draft(state: BotState) -> BotState:
        return {"draft": await load()}
    return load_draft


def make_interpret_instruction(interpret: Interpreter):
    async def interpret_instruction(state: BotState) -> BotState:
        reply = await interpret(state["instruction"], state["draft"])
        if reply.status == "clarification_needed":
            return {"question": (reply.question or "").strip() or NOT_UNDERSTOOD}
        return {"interpretation": reply}
    return interpret_instruction


def validate_ops(state: BotState) -> BotState:
    """Convert to JSON Patch, apply to a copy and schema-check. A failure becomes a question."""
    interpretation = state["interpretation"]
    raw = interpretation.raw_output
    try:
        operations = to_patch(state["draft"], interpretation.operations, state["instruction"])
    except ConversionError as exc:
        _log_failure("Bot operations could not be converted", raw, reason=exc.question)
        return {"question": exc.question}
    if not operations:
        _log_failure("Bot proposed no operations", raw)
        return {"question": NOT_UNDERSTOOD}
    try:
        new_doc, resolved = apply_operations(state["draft"], operations)
    except AppError as exc:
        _log_failure("Bot proposed an invalid change", raw,
                     error_code=exc.code, error=exc.message, details=exc.details)
        problems = "; ".join(f"{e['path']}: {e['problem']}"
                             for e in (exc.details or {}).get("errors", [])[:3])
        return {"question": f"I couldn't make that change safely ({problems or exc.message}). "
                            "Can you say exactly which item and field to change, and to what?"}
    if new_doc == state["draft"]:
        _log_failure("Bot proposal changes nothing", raw)
        return {"question": "That wouldn't change anything. What should be different?"}
    return {"operations": resolved}


def build_diff(state: BotState) -> BotState:
    """before/after per operation, following the same order the PATCH will use."""
    doc = state["draft"]
    changes = []
    for op in state["operations"]:
        pointer = jsonpointer.JsonPointer(op["path"])
        parent = jsonpointer.JsonPointer.from_parts(pointer.parts[:-1]).resolve(doc)
        inserting = op["op"] == "add" and isinstance(parent, list)
        before = None if inserting else copy.deepcopy(pointer.resolve(doc, None))
        doc = jsonpatch.apply_patch(doc, [copy.deepcopy(op)])
        changes.append({"path": op["path"], "before": before, "after": op.get("value")})
    return {"changes": changes}
