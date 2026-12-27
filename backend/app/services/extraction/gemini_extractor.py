"""
The one place that calls Gemini for extraction.

- System prompt: loaded at runtime from prompts/system_prompt.md (not hard-coded).
- Output: forced to the ExtractionResult schema (structured output, not free text).
- The system prompt and schema are identical on every call and come before the
  per-file content, so Gemini's implicit prompt caching can apply.

Retries (the SDK itself does not retry API errors with our client settings):
- Only HTTP 429 / 500 / 503, at most MAX_ATTEMPTS attempts per model.
- Exponential backoff ~2 s, 4 s (8 s if attempts are raised) with ±20% jitter.
  A server Retry-After (header or RetryInfo in the error body) is honoured when longer.
- Everything (all attempts, waits and a fallback) fits in TOTAL_BUDGET_S; each
  call's deadline is the time left in that budget.
- If the main model still answers 503 after its retries, GEMINI_FALLBACK_MODEL
  (if set) gets the same retry treatment with the remaining budget.
"""

import asyncio
import random
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from app.core.config import settings
from app.core.gemini import get_gemini_client
from app.core.logging import get_logger
from app.schemas.extraction import ExtractionResult
from app.services.extraction.errors import ModelError

logger = get_logger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "system_prompt.md"
# Bump whenever prompts/system_prompt.md changes. Stored in checks_json with each
# extraction so results can be traced to the prompt that produced them.
#   "1" 28 Nov initial · "2" 30 Nov GD&T/finish/tolerance-table rules ·
#   "3" 30 Nov material/quantity/bracket/no-conversion/feature rules ·
#   "4" 1 Dec box_2d around each GD&T frame (for the optional symbol re-check) ·
#   "5" 1 Dec GD&T table rows are not frames (they go to unclassified) ·
#   "6" 2 Dec list repeated frames in every view; write Ø ± µ ° as characters ·
#   "7" 25 Dec counterbores (both depths, hole_part); every finish symbol, a link only
#       when clear, a note defining a symbol is no general finish ·
#   "8" 25 Dec a counterbore is wider and shallower than its hole
PROMPT_VERSION = "8"

# Must stay below the 8-min EXTRACTION_TIMEOUT_S in service.py.
TOTAL_BUDGET_S = 420
RETRYABLE_CODES = frozenset({429, 500, 503})
MAX_ATTEMPTS = 3
BACKOFF_BASE_S = 2.0
JITTER = 0.2
MIN_CALL_TIME_S = 5.0  # don't start an attempt with less time than this left

_sleep = asyncio.sleep  # patched in tests


@dataclass(frozen=True)
class ExtractionOutput:
    result: ExtractionResult
    model: str  # model that produced the result (the fallback model if it was used)
    # time.monotonic() value at which the shared Gemini budget ends. The optional GD&T
    # re-check works inside what is left of it. None = unknown (tests).
    deadline: float | None = None


@lru_cache(maxsize=1)
def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _config(timeout_s: float, system_prompt: str | None = None,
            schema: type | None = None,
            temperature: float | None = None) -> types.GenerateContentConfig:
    # temperature None = not sent (Gemini's default), as before it was a parameter.
    return types.GenerateContentConfig(
        system_instruction=system_prompt or load_system_prompt(),
        response_mime_type="application/json",
        response_schema=schema or ExtractionResult,
        temperature=temperature,
        # The SDK also sends this to Google as the server-side deadline.
        http_options=types.HttpOptions(timeout=int(timeout_s * 1000)),
    )


def backoff_delay(attempt: int) -> float:
    """attempt 1 -> ~2 s, 2 -> ~4 s, 3 -> ~8 s (±JITTER)."""
    base = BACKOFF_BASE_S * (2 ** (attempt - 1))
    return base * random.uniform(1 - JITTER, 1 + JITTER)


def retry_after_seconds(exc: genai_errors.APIError) -> float | None:
    """Server-requested wait: Retry-After header, or google.rpc.RetryInfo in the body."""
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value:
        try:
            return float(value)
        except ValueError:
            pass  # HTTP-date form: ignore, fall back to backoff
    details = exc.details if isinstance(exc.details, dict) else {}
    for d in (details.get("error") or details).get("details", []) or []:
        if isinstance(d, dict) and "RetryInfo" in str(d.get("@type", "")):
            m = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(d.get("retryDelay", "")))
            if m:
                return float(m.group(1))
    return None


async def _generate_with_retries(model: str, contents: list, deadline: float,
                                 system_prompt: str | None = None, schema: type | None = None,
                                 *, temperature: float | None = None):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        remaining = deadline - time.monotonic()
        if remaining < MIN_CALL_TIME_S:
            raise ModelError(f"Gemini time budget ({TOTAL_BUDGET_S}s) used up before a "
                             f"successful call to {model}")
        try:
            return await get_gemini_client().aio.models.generate_content(
                model=model, contents=contents,
                config=_config(remaining, system_prompt, schema, temperature),
            )
        except genai_errors.APIError as exc:
            if exc.code not in RETRYABLE_CODES or attempt == MAX_ATTEMPTS:
                raise
            delay = backoff_delay(attempt)
            server_wait = retry_after_seconds(exc)
            if server_wait is not None:
                delay = max(delay, server_wait)
            if delay > deadline - time.monotonic() - MIN_CALL_TIME_S:
                raise  # not enough time left to wait and try again
            logger.warning("Gemini call failed, retrying", extra={
                "model": model, "attempt": attempt, "code": exc.code,
                "retry_in_s": round(delay, 1), "server_retry_after_s": server_wait,
            })
            await _sleep(delay)
    raise AssertionError("unreachable")


def _log_usage(model: str, response, purpose: str = "extraction") -> None:
    u = getattr(response, "usage_metadata", None)
    if u is None:
        return
    by_modality = {
        str(getattr(d.modality, "value", d.modality)): d.token_count
        for d in (u.prompt_tokens_details or [])
    }
    logger.info("Gemini usage", extra={
        "purpose": purpose,
        "model": model,
        "prompt_tokens": u.prompt_token_count,
        "prompt_tokens_by_modality": by_modality,
        "cached_tokens": u.cached_content_token_count,
        "output_tokens": u.candidates_token_count,
        "thinking_tokens": u.thoughts_token_count,
    })


async def generate(contents: list, *, deadline: float, system_prompt: str | None = None,
                   schema: type | None = None, purpose: str = "extraction"):
    """
    One structured Gemini call with the shared retry + fallback logic, inside `deadline`
    (a time.monotonic() value). Returns (response, model used) or raises ModelError.
    """
    model = settings.GEMINI_MODEL
    try:
        try:
            response = await _generate_with_retries(model, contents, deadline,
                                                    system_prompt, schema)
        except genai_errors.APIError as exc:
            fallback = settings.GEMINI_FALLBACK_MODEL
            if exc.code != 503 or not fallback or fallback == model:
                raise
            logger.warning("Main model overloaded after retries, using fallback model",
                           extra={"model": model, "fallback_model": fallback})
            model = fallback
            response = await _generate_with_retries(model, contents, deadline,
                                                    system_prompt, schema)
    except genai_errors.APIError as exc:
        raise ModelError(f"Gemini API error {exc.code} ({model}): {exc.message}") from exc
    except ModelError:
        raise
    except Exception as exc:  # network errors, client timeouts
        raise ModelError(f"Gemini request failed ({model}): {type(exc).__name__}: {exc}") from exc

    _log_usage(model, response, purpose)

    if not response.text:
        reason = response.candidates[0].finish_reason if response.candidates else None
        raise ModelError(f"Gemini returned an empty response ({model}, finish_reason={reason})")
    return response, model


async def extract(contents: list) -> ExtractionOutput:
    """Send the file content to Gemini; return the validated extraction (+ model used) or raise ModelError."""
    deadline = time.monotonic() + TOTAL_BUDGET_S
    response, model = await generate(contents, deadline=deadline)
    try:
        result = ExtractionResult.model_validate_json(response.text)
    except ValidationError as exc:
        raise ModelError(
            f"Gemini output ({model}) does not match the extraction schema: "
            f"{exc.error_count()} error(s): {str(exc)[:500]}"
        ) from exc
    return ExtractionOutput(result=result, model=model, deadline=deadline)
