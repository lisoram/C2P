"""The catch-all handler: any unhandled error is a 500 in the envelope; the exception goes
to the log with the request ID, never into the response."""

import asyncio
import json
import logging

from starlette.requests import Request

from app.main import internal_error_handler


def _request(origin: str | None = None) -> Request:
    headers = [(b"origin", origin.encode())] if origin else []
    request = Request(
        {
            "type": "http",
            "method": "PUT",
            "path": "/api/v1/shops/X/tools/Y",
            "headers": headers,
            "query_string": b"",
        }
    )
    request.state.request_id = "req-123"
    return request


def test_response_is_the_envelope_without_the_exception(caplog):
    secret = RuntimeError("password=hunter2 at line 42")
    with caplog.at_level(logging.ERROR):
        response = asyncio.run(internal_error_handler(_request(), secret))
    body = json.loads(response.body)
    assert response.status_code == 500
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["error"]["details"] == {"request_id": "req-123"}
    assert "hunter2" not in response.body.decode() and "RuntimeError" not in response.body.decode()
    assert response.headers["X-Request-Id"] == "req-123"

    [record] = [r for r in caplog.records if r.getMessage() == "Unhandled error"]
    assert record.request_id == "req-123"
    assert record.method == "PUT" and record.path == "/api/v1/shops/X/tools/Y"
    assert record.exc_info[1] is secret  # the traceback is in the log


def test_browser_can_read_it_from_an_allowed_origin():
    response = asyncio.run(internal_error_handler(_request("http://localhost:3000"), ValueError()))
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    other = asyncio.run(internal_error_handler(_request("http://evil.test"), ValueError()))
    assert "access-control-allow-origin" not in other.headers
