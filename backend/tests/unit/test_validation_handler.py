"""The 422 envelope must serialise errors from custom validators (ValueError in ctx)."""

import asyncio
import json

from fastapi.exceptions import RequestValidationError

from app.main import validation_exception_handler


def test_value_error_from_a_validator_is_sent_as_its_message():
    exc = RequestValidationError(
        [
            {
                "type": "value_error",
                "loc": ("body",),
                "msg": "Value error, give at least one item",
                "input": {"items": []},
                "ctx": {"error": ValueError("give at least one item")},
            }
        ]
    )
    response = asyncio.run(validation_exception_handler(None, exc))
    assert response.status_code == 422
    body = json.loads(response.body)
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["details"]["errors"][0]["ctx"] == {"error": "give at least one item"}
