"""OpenAPI declarations for the error envelope (documentation only)."""

from typing import Any

from app.models.health import ErrorEnvelope


def error_responses(*status_codes: int | str) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorEnvelope} for code in status_codes}
