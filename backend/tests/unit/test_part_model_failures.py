"""
Module 2.5: a failed Gemini call is classified for the error log (failures.py): overload,
quota, auth, timeout, bad request... The API answer does not change (503 AI_UNAVAILABLE).
"""

import httpx
import pytest
from google.genai import errors as genai_errors

from app.services.extraction.errors import ModelError
from app.services.part_model import failures
from app.services.part_model.failures import GenerationFailed, classify
from app.services.part_model.structuring import structure_features


def api_error(code: int, status: str | None = None, message: str = "x"):
    """As the client raises them: ServerError for 5xx, ClientError for 4xx."""
    cls = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return cls(code, {"error": {"code": code, "status": status, "message": message}})


@pytest.mark.parametrize(
    "exc, kind",
    [
        (api_error(503, "UNAVAILABLE", "The model is overloaded."), "overload"),
        (api_error(429, "RESOURCE_EXHAUSTED", "Quota exceeded"), "quota"),
        (api_error(401, "UNAUTHENTICATED"), "auth"),
        (api_error(403, "PERMISSION_DENIED"), "auth"),
        (api_error(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key."),
         "auth"),
        (api_error(504, "DEADLINE_EXCEEDED"), "timeout"),
        (api_error(400, "INVALID_ARGUMENT", "Request contains an invalid argument."),
         "bad_request"),
        (api_error(404, "NOT_FOUND", "models/x is not found"), "bad_request"),
        (api_error(500, "INTERNAL"), "server_error"),
        # only a code (no status text): the code decides
        (api_error(503), "overload"),
        (api_error(429), "quota"),
        (api_error(408), "timeout"),
        # a status text decides over the code
        (api_error(500, "UNAVAILABLE"), "overload"),
        (api_error(400, "RESOURCE_EXHAUSTED"), "quota"),
        (httpx.ReadTimeout("read timed out"), "timeout"),
        (TimeoutError(), "timeout"),
        (ModelError("Gemini time budget (180s) used up before a successful call to m"),
         "timeout"),
        (httpx.ConnectError("connection refused"), "network"),
        (ValueError("odd"), "other"),
    ],
)  # fmt: skip
def test_classify(exc, kind):
    assert classify(exc, "m").kind == kind


def test_the_failure_has_type_message_code_status_and_model():
    f = classify(api_error(503, "UNAVAILABLE", "The model is overloaded."), "gemini-x")
    assert f.as_dict() == {
        "kind": "overload",
        "error_type": "ServerError",
        "message": "The model is overloaded.",
        "http_code": 503,
        "status": "UNAVAILABLE",
        "model": "gemini-x",
    }
    assert len(classify(ValueError("y" * 2000)).message) == 500


@pytest.fixture
def gemini(monkeypatch):
    from app.core.config import settings
    from app.services.extraction import gemini_extractor

    plan = {}

    class Response:
        def __init__(self, text):
            self.text, self.candidates = text, []

    async def fake_retries(model, *args, **kwargs):
        outcome = plan["outcome"]
        if isinstance(outcome, BaseException):
            raise outcome
        return Response(outcome)

    monkeypatch.setattr(gemini_extractor, "_generate_with_retries", fake_retries)
    monkeypatch.setattr(gemini_extractor, "_log_usage", lambda *a, **k: None)
    monkeypatch.setattr(settings, "PART_MODEL_GEMINI_MODEL", "strong")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL", None)
    return plan


@pytest.mark.parametrize(
    "outcome, kind",
    [
        (api_error(503, "UNAVAILABLE"), "overload"),
        (api_error(429, "RESOURCE_EXHAUSTED"), "quota"),
        (httpx.ReadTimeout("t"), "timeout"),
        (ModelError("Gemini time budget (180s) used up before a successful call to strong"),
         "timeout"),
        ("", "empty_response"),
        ("not json", "bad_output"),
        ('["a list"]', "bad_output"),
    ],
)  # fmt: skip
async def test_every_call_failure_carries_its_kind(gemini, outcome, kind):
    gemini["outcome"] = outcome
    with pytest.raises(GenerationFailed) as raised:
        await structure_features({}, [], {})
    assert raised.value.failure.kind == kind and raised.value.failure.model == "strong"
    assert isinstance(raised.value, ModelError)  # the service answers it like before


def test_a_plain_model_error_is_still_classified():
    """A ModelError raised elsewhere (no failure attached) still gets a kind for the log."""
    assert failures.classify(ModelError("something")).kind == "other"
