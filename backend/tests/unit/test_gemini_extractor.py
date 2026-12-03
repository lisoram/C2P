"""Unit tests for the Gemini call: retries, backoff, Retry-After, fallback, budget."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from google.genai import errors as genai_errors

from app.schemas.extraction import ExtractionResult
from app.services.extraction import gemini_extractor as ge
from app.services.extraction.errors import ModelError
from tests.fakes import sample_extraction

OK_TEXT = ExtractionResult.model_validate(sample_extraction()).model_dump_json()


def _ok():
    return SimpleNamespace(text=OK_TEXT, candidates=[], usage_metadata=None)


def _err(code, headers=None, details=None):
    resp = SimpleNamespace(headers=headers or {})
    body = details or {"error": {"code": code, "message": f"err {code}", "status": "X"}}
    return genai_errors.APIError(code, body, resp)


@pytest.fixture
def gemini():
    """Patch the client; collect sleeps instead of waiting."""
    calls = AsyncMock()
    client = MagicMock()
    client.aio.models.generate_content = calls
    sleeps: list[float] = []

    async def fake_sleep(s):
        sleeps.append(s)

    with patch.object(ge, "get_gemini_client", return_value=client), \
         patch.object(ge, "_sleep", fake_sleep), \
         patch.object(ge.settings, "GEMINI_MODEL", "main-model"), \
         patch.object(ge.settings, "GEMINI_FALLBACK_MODEL", None):
        yield calls, sleeps


def _run():
    return asyncio.run(ge.extract(["x"]))


def _models(calls):
    return [c.kwargs["model"] for c in calls.await_args_list]


def test_success_first_try(gemini):
    calls, sleeps = gemini
    calls.side_effect = [_ok()]
    out = _run()
    assert isinstance(out.result, ExtractionResult) and out.model == "main-model"
    assert calls.await_count == 1 and sleeps == []


@pytest.mark.parametrize("code", [429, 500, 503])
def test_retries_retryable_codes_then_succeeds(gemini, code):
    calls, sleeps = gemini
    calls.side_effect = [_err(code), _err(code), _ok()]
    _run()
    assert calls.await_count == 3
    assert 1.6 <= sleeps[0] <= 2.4 and 3.2 <= sleeps[1] <= 4.8    # ~2 s, ~4 s with jitter


@pytest.mark.parametrize("code", [400, 401, 403, 404, 504])
def test_no_retry_for_other_codes(gemini, code):
    calls, sleeps = gemini
    calls.side_effect = [_err(code)]
    with pytest.raises(ModelError, match=f"error {code}"):
        _run()
    assert calls.await_count == 1 and sleeps == []


def test_max_three_attempts(gemini):
    calls, sleeps = gemini
    calls.side_effect = [_err(500)] * 5
    with pytest.raises(ModelError, match="error 500"):
        _run()
    assert calls.await_count == 3 and len(sleeps) == 2


def test_retry_after_header_is_honoured(gemini):
    calls, sleeps = gemini
    calls.side_effect = [_err(429, headers={"Retry-After": "11"}), _ok()]
    _run()
    assert sleeps == [11.0]


def test_retry_info_in_body_is_honoured(gemini):
    calls, sleeps = gemini
    body = {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED",
                      "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                   "retryDelay": "17s"}]}}
    calls.side_effect = [_err(429, details=body), _ok()]
    _run()
    assert sleeps == [17.0]


def test_retry_after_longer_than_budget_stops(gemini):
    calls, sleeps = gemini
    calls.side_effect = [_err(429, headers={"Retry-After": "9999"})]
    with pytest.raises(ModelError, match="error 429"):
        _run()
    assert sleeps == []


def test_fallback_used_after_503_retries(gemini):
    calls, sleeps = gemini
    calls.side_effect = [_err(503)] * 3 + [_ok()]
    with patch.object(ge.settings, "GEMINI_FALLBACK_MODEL", "fallback-model"):
        out = _run()
    assert _models(calls) == ["main-model"] * 3 + ["fallback-model"]
    assert out.model == "fallback-model"          # recorded in checks_json


def test_no_fallback_for_429(gemini):
    calls, _ = gemini
    calls.side_effect = [_err(429)] * 3 + [_ok()]
    with patch.object(ge.settings, "GEMINI_FALLBACK_MODEL", "fallback-model"):
        with pytest.raises(ModelError, match="error 429"):
            _run()
    assert _models(calls) == ["main-model"] * 3


def test_fallback_failure_reports_fallback_model(gemini):
    calls, _ = gemini
    calls.side_effect = [_err(503)] * 6
    with patch.object(ge.settings, "GEMINI_FALLBACK_MODEL", "fallback-model"):
        with pytest.raises(ModelError, match=r"503 \(fallback-model\)"):
            _run()
    assert calls.await_count == 6


def test_each_call_deadline_is_remaining_budget(gemini):
    calls, _ = gemini
    calls.side_effect = [_ok()]
    _run()
    timeout_ms = calls.await_args.kwargs["config"].http_options.timeout
    assert ge.TOTAL_BUDGET_S * 1000 - 2000 <= timeout_ms <= ge.TOTAL_BUDGET_S * 1000


def test_budget_used_up_stops(gemini):
    calls, _ = gemini
    with patch.object(ge, "TOTAL_BUDGET_S", 1):
        with pytest.raises(ModelError, match="budget"):
            _run()
    assert calls.await_count == 0


def test_network_error_becomes_model_error(gemini):
    calls, _ = gemini
    calls.side_effect = [ConnectionError("reset")]
    with pytest.raises(ModelError, match="ConnectionError"):
        _run()


def test_invalid_json_becomes_model_error(gemini):
    calls, _ = gemini
    calls.side_effect = [SimpleNamespace(text='{"metadata": []}', candidates=[],
                                         usage_metadata=None)]
    with pytest.raises(ModelError, match="does not match the extraction schema"):
        _run()


def test_media_resolution_setting_applied_to_images():
    from app.services.extraction import service
    with patch.object(service.settings, "GEMINI_MEDIA_RESOLUTION", "ultra_high"):
        part = asyncio.run(service.build_model_input("png", "a.png", b"img"))[0]
    assert part.media_resolution.level.value == "MEDIA_RESOLUTION_ULTRA_HIGH"
    with patch.object(service.settings, "GEMINI_MEDIA_RESOLUTION", None):
        part = asyncio.run(service.build_model_input("png", "a.png", b"img"))[0]
    assert part.media_resolution is None
