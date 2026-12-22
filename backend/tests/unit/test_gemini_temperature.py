"""
Module 2.5 Part A 2: the optional temperature of Module 1's Gemini helper.
Without it the request is exactly what it was before the parameter existed.
"""

import time
from unittest.mock import AsyncMock, MagicMock, patch

from google.genai import types

from app.services.extraction import gemini_extractor as ge


def _sent(config: types.GenerateContentConfig) -> dict:
    """What the SDK sends (it drops None values)."""
    return config.model_dump(exclude_none=True)


def _before(timeout_s, system_prompt, schema) -> types.GenerateContentConfig:
    """_config as it was before the parameter (copied from the previous version)."""
    return types.GenerateContentConfig(
        system_instruction=system_prompt or ge.load_system_prompt(),
        response_mime_type="application/json",
        response_schema=schema or ge.ExtractionResult,
        http_options=types.HttpOptions(timeout=int(timeout_s * 1000)),
    )


def test_default_config_is_unchanged():
    assert _sent(ge._config(30, "sys", None)) == _sent(_before(30, "sys", None))
    assert "temperature" not in _sent(ge._config(30))


def test_temperature_is_sent_when_given():
    assert _sent(ge._config(30, "sys", None, 0.0))["temperature"] == 0.0


async def _sent_by_retries(**kwargs):
    client = MagicMock()
    client.aio.models.generate_content = AsyncMock(return_value="response")
    with patch.object(ge, "get_gemini_client", return_value=client):
        await ge._generate_with_retries("m", ["c"], time.monotonic() + 60, "sys", None, **kwargs)
    return client.aio.models.generate_content.call_args.kwargs["config"].temperature


async def test_retry_helper_passes_the_temperature_only_when_given():
    assert await _sent_by_retries() is None
    assert await _sent_by_retries(temperature=0.0) == 0.0
