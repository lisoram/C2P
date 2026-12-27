"""
Module 2.5: why a Gemini call for the part model failed, as data for the error log.

The API answer stays the same for every failure (503 AI_UNAVAILABLE, "nothing was changed").
The log record of a failed generation ("Part-model generation failed") carries `failure`:
what kind of failure it was, the underlying error type and message, the HTTP code and status
Gemini gave, and the model. So an overload can be told apart from a quota, a key problem, a
timeout or a request Gemini refused without calling Gemini again.

kind:
- overload      503 / UNAVAILABLE - Gemini is busy; trying later may work
- quota         429 / RESOURCE_EXHAUSTED - rate limit or quota used up
- auth          401, 403, UNAUTHENTICATED / PERMISSION_DENIED, or an invalid API key
- timeout       408, 504, DEADLINE_EXCEEDED, a client timeout, or the time budget used up
- bad_request   other 4xx (INVALID_ARGUMENT, a model that does not exist...)
- server_error  other 5xx
- network       no answer at all (connection errors)
- empty_response  an answer with no text (finish_reason in the message)
- bad_output    an answer that is not JSON in the expected shape
- other         anything else
"""

import asyncio
from dataclasses import asdict, dataclass
from typing import Literal

from google.genai import errors as genai_errors

from app.services.extraction.errors import ModelError

FailureKind = Literal[
    "overload",
    "quota",
    "auth",
    "timeout",
    "bad_request",
    "server_error",
    "network",
    "empty_response",
    "bad_output",
    "other",
]
_MESSAGE_CHARS = 500
_BY_STATUS = {
    "UNAVAILABLE": "overload",
    "RESOURCE_EXHAUSTED": "quota",
    "UNAUTHENTICATED": "auth",
    "PERMISSION_DENIED": "auth",
    "DEADLINE_EXCEEDED": "timeout",
}
_BY_CODE = {503: "overload", 429: "quota", 401: "auth", 403: "auth", 408: "timeout", 504: "timeout"}


@dataclass(frozen=True)
class GenerationFailure:
    kind: FailureKind
    error_type: str  # the underlying exception class (APIError, ReadTimeout...)
    message: str
    http_code: int | None = None
    status: str | None = None  # Gemini's status text (UNAVAILABLE, RESOURCE_EXHAUSTED...)
    model: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


class GenerationFailed(ModelError):
    """A ModelError with the classified failure (`failure`); the API answers it like any
    ModelError."""

    def __init__(self, message: str, failure: GenerationFailure) -> None:
        super().__init__(message)
        self.failure = failure


def _api_kind(exc: genai_errors.APIError) -> FailureKind:
    status = str(getattr(exc, "status", "") or "").upper()
    code = getattr(exc, "code", None)
    if "API KEY" in str(getattr(exc, "message", "") or "").upper():
        return "auth"  # Gemini answers an invalid key with 400 INVALID_ARGUMENT
    if status in _BY_STATUS:
        return _BY_STATUS[status]
    if code in _BY_CODE:
        return _BY_CODE[code]
    if isinstance(code, int) and 400 <= code < 500:
        return "bad_request"
    if isinstance(code, int) and code >= 500:
        return "server_error"
    return "other"


def _is_timeout(exc: BaseException) -> bool:
    return isinstance(exc, TimeoutError | asyncio.TimeoutError) or "timeout" in (
        type(exc).__name__.lower()
    )


def classify(exc: BaseException, model: str | None = None) -> GenerationFailure:
    """The failure behind an exception raised while calling Gemini."""
    message = str(getattr(exc, "message", None) or exc)[:_MESSAGE_CHARS]
    if isinstance(exc, genai_errors.APIError):
        return GenerationFailure(
            kind=_api_kind(exc),
            error_type=type(exc).__name__,
            message=message,
            http_code=exc.code,
            status=getattr(exc, "status", None),
            model=model,
        )
    if isinstance(exc, GenerationFailed):
        return exc.failure
    if _is_timeout(exc) or (isinstance(exc, ModelError) and "time budget" in str(exc)):
        kind: FailureKind = "timeout"
    elif isinstance(exc, ModelError):
        kind = "other"
    elif isinstance(exc, ConnectionError | OSError) or "connect" in type(exc).__name__.lower():
        kind = "network"
    else:
        kind = "other"
    return GenerationFailure(kind=kind, error_type=type(exc).__name__, message=message, model=model)


def failed(message: str, kind: FailureKind, model: str | None) -> GenerationFailed:
    """A failure found in Gemini's answer itself (empty, not JSON)."""
    return GenerationFailed(
        message,
        GenerationFailure(kind=kind, error_type="ModelError", message=message[:_MESSAGE_CHARS],
                          model=model),
    )  # fmt: skip
