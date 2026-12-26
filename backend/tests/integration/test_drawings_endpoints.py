"""
Integration tests for /api/v1/drawings (full FastAPI stack: routing, validation,
error envelope, background task wiring). Postgres and GridFS are replaced with
in-memory fakes via dependency overrides; extraction (Gemini) is mocked.
"""

from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from starlette.testclient import TestClient

from app.core.timeutils import now_ist
from tests.fakes import FakeProjects, FakeRepo, FakeStorage, sample_extraction

PROJECTS = FakeProjects()
INTO = {"project_id": str(PROJECTS.id)}


@pytest.fixture
def env():
    from app.main import app
    from app.services.drawing_repository import get_drawing_repository
    from app.services.project_repository import get_project_repository
    from app.services.storage import get_file_storage

    repo, storage = FakeRepo(), FakeStorage()
    app.dependency_overrides[get_drawing_repository] = lambda: repo
    app.dependency_overrides[get_file_storage] = lambda: storage
    app.dependency_overrides[get_project_repository] = lambda: PROJECTS
    with patch("app.api.v1.drawings.run_extraction", new_callable=AsyncMock) as run:
        yield TestClient(app), repo, storage, run
    app.dependency_overrides.clear()


def _assert_envelope(resp, status, code):
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str)
    assert isinstance(body["error"]["details"], dict)
    return body["error"]["details"]


# ── POST /api/v1/drawings ────────────────────────────────────────────────────
def test_upload_accepted_and_extraction_scheduled(env):
    client, repo, storage, run = env
    resp = client.post("/api/v1/drawings", data=INTO, files={"file": ("part.PNG", b"\x89PNG..", "image/png")})
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["status"] == "uploaded"
    assert body["file_type"] == "png"
    assert body["created_at"].endswith("+05:30")             # IST
    assert storage.files[body["mongo_file_id"]] == b"\x89PNG.."
    run.assert_awaited_once()
    assert str(run.await_args.args[0]) == body["drawing_id"]


def test_upload_unsupported_type_400_nothing_stored(env):
    client, repo, storage, run = env
    resp = client.post("/api/v1/drawings", data=INTO, files={"file": ("notes.txt", b"hello", "text/plain")})
    details = _assert_envelope(resp, 400, "UNSUPPORTED_FILE_TYPE")
    assert ".dwg" in details["accepted"]
    assert storage.files == {} and repo.drawings == {}
    run.assert_not_awaited()


def test_upload_too_large_413(env):
    client, repo, storage, run = env
    from app.core.config import settings
    with patch.object(settings, "MAX_UPLOAD_MB", 1):
        resp = client.post("/api/v1/drawings", data=INTO,
                           files={"file": ("big.pdf", b"x" * (1024 * 1024 + 1), "application/pdf")})
    _assert_envelope(resp, 413, "FILE_TOO_LARGE")
    assert storage.files == {}


def test_upload_empty_file_400(env):
    client, *_ = env
    resp = client.post("/api/v1/drawings", data=INTO, files={"file": ("a.dxf", b"", "image/vnd.dxf")})
    _assert_envelope(resp, 400, "EMPTY_FILE")


def test_upload_missing_file_field_422(env):
    client, *_ = env
    resp = client.post("/api/v1/drawings", data={"nope": "1"})
    _assert_envelope(resp, 422, "VALIDATION_ERROR")


def test_upload_needs_a_project_of_yours(env):
    client, repo, storage, run = env
    png = {"file": ("a.png", b"x", "image/png")}
    _assert_envelope(client.post("/api/v1/drawings", files=png), 422, "VALIDATION_ERROR")
    other = {"project_id": "00000000-0000-0000-0000-000000000001"}
    _assert_envelope(client.post("/api/v1/drawings", data=other, files=png), 404,
                     "PROJECT_NOT_FOUND")
    assert storage.files == {} and repo.drawings == {}


# ── GET /api/v1/drawings/{id} ────────────────────────────────────────────────
def test_get_drawing(env):
    client, repo, *_ = env
    d = repo.add(file_name="a.step", file_type="step")
    resp = client.get(f"/api/v1/drawings/{d.id}")
    assert resp.status_code == 200
    assert resp.json()["file_name"] == "a.step"
    assert resp.json()["status"] == "uploaded"


def test_get_drawing_404(env):
    client, *_ = env
    resp = client.get("/api/v1/drawings/00000000-0000-0000-0000-000000000000")
    _assert_envelope(resp, 404, "DRAWING_NOT_FOUND")


def test_get_drawing_bad_uuid_422(env):
    client, *_ = env
    _assert_envelope(client.get("/api/v1/drawings/not-a-uuid"), 422, "VALIDATION_ERROR")


def test_get_drawing_stuck_upload_becomes_interrupted(env):
    client, repo, *_ = env
    d = repo.add(created_at=now_ist() - timedelta(minutes=15))
    body = client.get(f"/api/v1/drawings/{d.id}").json()
    assert (body["status"], body["error_code"]) == ("failed", "INTERRUPTED")


# ── GET /api/v1/drawings/{id}/extraction ─────────────────────────────────────
def test_extraction_200_when_extracted(env):
    client, repo, *_ = env
    import asyncio
    d = repo.add()
    asyncio.run(repo.save_extraction(d.id, sample_extraction(), {"rules_version": "1"}))
    resp = client.get(f"/api/v1/drawings/{d.id}/extraction")
    assert resp.status_code == 200
    body = resp.json()
    assert list(body["raw_json"]) == list(sample_extraction())   # 11 keys, in order
    assert body["checks_json"]["rules_version"] == "1"
    assert body["extracted_at"].endswith("+05:30")


def test_extraction_409_not_ready(env):
    client, repo, *_ = env
    d = repo.add(status="uploaded")
    details = _assert_envelope(client.get(f"/api/v1/drawings/{d.id}/extraction"),
                               409, "EXTRACTION_NOT_READY")
    assert details == {"status": "uploaded"}


def test_extraction_409_failed_with_reason(env):
    client, repo, *_ = env
    d = repo.add(status="failed", error_code="DWG_CONVERSION_FAILED",
                 error_detail="ODA File Converter is not configured.")
    details = _assert_envelope(client.get(f"/api/v1/drawings/{d.id}/extraction"),
                               409, "EXTRACTION_FAILED")
    assert details == {"status": "failed", "error_code": "DWG_CONVERSION_FAILED",
                       "error_detail": "ODA File Converter is not configured."}


def test_extraction_404_unknown_drawing(env):
    client, *_ = env
    resp = client.get("/api/v1/drawings/00000000-0000-0000-0000-000000000000/extraction")
    _assert_envelope(resp, 404, "DRAWING_NOT_FOUND")


def test_unknown_route_uses_envelope(env):
    client, *_ = env
    _assert_envelope(client.get("/api/v1/nope"), 404, "HTTP_404")
