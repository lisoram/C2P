"""
The one place that calls Gemini for extraction.

- System prompt: loaded at runtime from prompts/system_prompt.md (not hard-coded).
- Output: forced to the ExtractionResult schema (structured output, not free text).
- The system prompt and schema are identical on every call and come before the
  per-file content, so Gemini's implicit prompt caching can apply.
"""

from functools import lru_cache
from pathlib import Path

from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from app.core.config import settings
from app.core.gemini import get_gemini_client
from app.schemas.extraction import ExtractionResult
from app.services.extraction.errors import ModelError

PROMPT_PATH = Path(__file__).parent / "prompts" / "system_prompt.md"
# Sent to Google as the server deadline (X-Server-Timeout). Must stay below the
# 8-min EXTRACTION_TIMEOUT_S in service.py. 3 min was too short for gemini-3.5-flash.
GEMINI_TIMEOUT_MS = 420_000


@lru_cache(maxsize=1)
def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _config() -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=load_system_prompt(),
        response_mime_type="application/json",
        response_schema=ExtractionResult,
        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
    )


async def extract(contents: list) -> ExtractionResult:
    """Send the file content to Gemini; return the validated extraction or raise ModelError."""
    try:
        response = await get_gemini_client().aio.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=contents,
            config=_config(),
        )
    except genai_errors.APIError as exc:
        raise ModelError(f"Gemini API error {exc.code}: {exc.message}") from exc

    if not response.text:
        reason = None
        if response.candidates:
            reason = response.candidates[0].finish_reason
        raise ModelError(f"Gemini returned an empty response (finish_reason={reason})")

    try:
        return ExtractionResult.model_validate_json(response.text)
    except ValidationError as exc:
        raise ModelError(
            f"Gemini output does not match the extraction schema: {exc.error_count()} error(s): "
            f"{str(exc)[:500]}"
        ) from exc
