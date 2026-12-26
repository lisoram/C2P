"""
Integration tests for the verification endpoints (full FastAPI stack). Postgres,
Gemini and Qdrant are replaced with in-memory fakes.
"""

import copy
import uuid
from unittest.mock import AsyncMock

import pytest
from starlette.testclient import TestClient

from app.agents.verification_bot.schemas import BotInterpretation, BotOperation
from app.services.extraction.errors import ModelError
from app.services.verification.knowledge_base import KnowledgeBaseError
from tests.fakes import (
    FakeKnowledgeBase,
    FakeRepo,
    FakeVerificationRepo,
    add_extracted,
    sample_extraction,
)


@pytest.fixture
def env():
    from app.agents.verification_bot.nodes import get_bot_interpreter
    from app.main import app
    from app.services.drawing_repository import get_drawing_repository
    from app.services.verification.knowledge_base import get_knowledge_base
    from app.services.verification.repository import get_verification_repository

    class Env:
        drawings = FakeRepo()
        rows = FakeVerificationRepo(drawings)
        kb = FakeKnowledgeBase()
        interpret = AsyncMock()
        client = TestClient(app)

        def url(self, drawing, suffix=""):
            return f"/api/v1/drawings/{drawing.id}/verification{suffix}"

    e = Env()
    app.dependency_overrides[get_drawing_repository] = lambda: e.drawings
    app.dependency_overrides[get_verification_repository] = lambda: e.rows
    app.dependency_overrides[get_knowledge_base] = lambda: e.kb
    app.dependency_overrides[get_bot_interpreter] = lambda: e.interpret
    yield e
    app.dependency_overrides.clear()


def envelope(resp, status, code):
    assert resp.status_code == status, resp.text
    error = resp.json()["error"]
    assert error["code"] == code
    return error["details"]


def replace(path, value, revision=1):
    return {"expected_revision": revision,
            "operations": [{"op": "replace", "path": path, "value": value}]}


def proposal(value=25):
    return BotInterpretation(status="proposed", operations=[
        BotOperation(op="replace", section="dimensions", item_id="d1", field="value",
                     value_kind="number", number_value=value)])


# ── GET ──────────────────────────────────────────────────────────────────────
def test_first_get_seeds_a_draft_from_the_extraction(env):
    drawing = add_extracted(env.drawings)
    body = env.client.get(env.url(drawing)).json()
    assert body["status"] == "pending" and body["revision"] == 1
    assert body["verified_json"] == sample_extraction()
    assert body["missing_fields"] == [] and body["can_confirm"] is True
    assert body["warnings"] == [] and body["verified_at"] is None
    assert body["created_at"].endswith("+05:30") and body["updated_at"].endswith("+05:30")
    again = env.client.get(env.url(drawing)).json()
    assert again["verification_id"] == body["verification_id"] and len(env.rows.rows) == 1


@pytest.mark.parametrize("status", ["uploaded", "failed"])
def test_not_extracted_409_on_every_endpoint(env, status):
    drawing = env.drawings.add(status=status)
    calls = [
        env.client.get(env.url(drawing)),
        env.client.patch(env.url(drawing), json=replace("/dimensions/0/value", 1)),
        env.client.post(env.url(drawing, "/bot"), json={"instruction": "x", "revision": 1}),
        env.client.post(env.url(drawing, "/confirm")),
    ]
    for resp in calls:
        assert envelope(resp, 409, "DRAWING_NOT_EXTRACTED") == {"status": status}
    assert env.rows.rows == {} and env.kb.calls == 0


def test_unknown_drawing_404(env):
    resp = env.client.get(f"/api/v1/drawings/{uuid.uuid4()}/verification")
    envelope(resp, 404, "DRAWING_NOT_FOUND")


# ── PATCH ────────────────────────────────────────────────────────────────────
def test_patch_edits_the_draft_only(env):
    drawing = add_extracted(env.drawings)
    original = copy.deepcopy(env.drawings.extractions[0].raw_json)
    resp = env.client.patch(env.url(drawing), json=replace("/dimensions/0/value", 25))
    assert resp.status_code == 200, resp.text
    assert resp.json()["revision"] == 2
    assert resp.json()["verified_json"]["dimensions"][0]["value"] == 25
    env.client.patch(env.url(drawing), json=replace("/material", [], revision=2))
    assert env.drawings.extractions[0].raw_json == original  # never modified


def test_patch_recomputes_the_gate_and_warnings(env):
    drawing = add_extracted(env.drawings)
    body = env.client.patch(env.url(drawing), json=replace("/dimensions", [])).json()
    assert body["status"] == "blocked_missing_fields"
    assert body["missing_fields"] == ["dimensions"] and body["can_confirm"] is False
    assert [(w["item_id"], w["ref"]) for w in body["warnings"]] == [("t1", "d1")]


def test_patch_stale_revision_409(env):
    drawing = add_extracted(env.drawings)
    env.client.patch(env.url(drawing), json=replace("/dimensions/0/value", 25))
    resp = env.client.patch(env.url(drawing), json=replace("/dimensions/0/value", 30))
    current = envelope(resp, 409, "STALE_REVISION")["current"]
    assert current["revision"] == 2 and current["verified_json"]["dimensions"][0]["value"] == 25


@pytest.mark.parametrize("body, code", [
    (replace("/dimensions/0/value", "abc"), "SCHEMA_VALIDATION_FAILED"),
    (replace("/p1_check", {}), "INVALID_PATCH"),
    ({"expected_revision": 1, "operations": []}, "VALIDATION_ERROR"),
    ({"expected_revision": 1,
      "operations": [{"op": "move", "path": "/notes/0", "from": "/notes/1"}]},
     "VALIDATION_ERROR"),
    ({"operations": [{"op": "remove", "path": "/notes/0"}]}, "VALIDATION_ERROR"),
])
def test_patch_invalid_422_writes_nothing(env, body, code):
    drawing = add_extracted(env.drawings)
    env.client.get(env.url(drawing))
    envelope(env.client.patch(env.url(drawing), json=body), 422, code)
    assert env.rows.rows[drawing.id].revision == 1
    assert env.rows.rows[drawing.id].verified_json == sample_extraction()


# ── bot ──────────────────────────────────────────────────────────────────────
def test_bot_proposes_without_writing_and_accepting_matches_a_manual_edit(env):
    by_bot, by_hand = add_extracted(env.drawings), add_extracted(env.drawings)
    env.client.get(env.url(by_bot))
    writes = env.rows.writes
    env.interpret.return_value = proposal()
    resp = env.client.post(env.url(by_bot, "/bot"), json={"instruction": "25", "revision": 1})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "proposed" and body["based_on_revision"] == 1
    assert body["changes"] == [{"path": "/dimensions/0/value", "before": 20, "after": 25}]
    assert env.rows.writes == writes  # rejecting = doing nothing
    assert env.rows.rows[by_bot.id].verified_json == sample_extraction()

    accepted = env.client.patch(env.url(by_bot), json={
        "expected_revision": body["based_on_revision"], "operations": body["operations"]})
    manual = env.client.patch(env.url(by_hand), json=replace("/dimensions/0/value", 25))
    assert accepted.json()["verified_json"] == manual.json()["verified_json"]
    assert accepted.json()["revision"] == manual.json()["revision"] == 2


def test_proposal_with_a_remove_can_be_sent_straight_back(env):
    drawing = add_extracted(env.drawings)
    env.interpret.return_value = BotInterpretation(
        status="proposed", operations=[BotOperation(op="remove", section="notes", item_id="n2")])
    body = env.client.post(env.url(drawing, "/bot"),
                           json={"instruction": "drop it", "revision": 1}).json()
    resp = env.client.patch(env.url(drawing), json={"expected_revision": 1,
                                                    "operations": body["operations"]})
    assert resp.status_code == 200, resp.text
    assert [n["id"] for n in resp.json()["verified_json"]["notes"]] == ["n1"]


def test_bot_before_any_get_creates_no_row(env):
    drawing = add_extracted(env.drawings)
    env.interpret.return_value = proposal()
    resp = env.client.post(env.url(drawing, "/bot"), json={"instruction": "25", "revision": 1})
    assert resp.json()["status"] == "proposed" and env.rows.rows == {}


def test_bot_clarification(env):
    drawing = add_extracted(env.drawings)
    env.interpret.return_value = BotInterpretation(status="clarification_needed",
                                                   question="Which one?")
    resp = env.client.post(env.url(drawing, "/bot"), json={"instruction": "x", "revision": 1})
    assert resp.json() == {"status": "clarification_needed", "question": "Which one?"}


def test_bot_stale_revision_409_without_calling_gemini(env):
    drawing = add_extracted(env.drawings)
    env.client.patch(env.url(drawing), json=replace("/dimensions/0/value", 25))
    resp = env.client.post(env.url(drawing, "/bot"), json={"instruction": "x", "revision": 1})
    envelope(resp, 409, "STALE_REVISION")
    env.interpret.assert_not_awaited()


def test_bot_gemini_down_503(env):
    drawing = add_extracted(env.drawings)
    env.interpret.side_effect = ModelError("Gemini API error 503")
    resp = env.client.post(env.url(drawing, "/bot"), json={"instruction": "x", "revision": 1})
    envelope(resp, 503, "AI_UNAVAILABLE")


# ── confirm ──────────────────────────────────────────────────────────────────
def test_confirm_freezes_and_is_idempotent(env):
    drawing = add_extracted(env.drawings)
    first = env.client.post(env.url(drawing, "/confirm"), json={"expected_revision": 1})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "confirmed" and body["verified_by"] == "Test User"
    assert body["verified_at"].endswith("+05:30") and body["can_confirm"] is False
    point = env.kb.points[uuid.UUID(body["verification_id"])]
    assert point["verified_at"] == body["verified_at"]

    second = env.client.post(env.url(drawing, "/confirm"))
    assert second.status_code == 200 and second.json() == body
    assert (env.kb.calls, len(env.rows.rows)) == (1, 1)

    assert env.client.get(f"/api/v1/drawings/{drawing.id}").json()["status"] == "verified"
    assert env.client.get(f"/api/v1/drawings/{drawing.id}/extraction").status_code == 200
    assert env.client.get(env.url(drawing)).json() == body

    envelope(env.client.patch(env.url(drawing), json=replace("/dimensions/0/value", 1)),
             409, "VERIFICATION_ALREADY_CONFIRMED")
    envelope(env.client.post(env.url(drawing, "/bot"), json={"instruction": "x", "revision": 1}),
             409, "VERIFICATION_ALREADY_CONFIRMED")
    env.interpret.assert_not_awaited()


def test_confirm_missing_fields_409(env):
    doc = sample_extraction() | {"dimensions": []}
    doc["material"] = doc["material"][1:]  # heat treatment only
    drawing = add_extracted(env.drawings, doc)
    resp = env.client.post(env.url(drawing, "/confirm"))
    assert envelope(resp, 409, "MISSING_REQUIRED_FIELDS") == {
        "missing_fields": ["dimensions", "material"]}
    assert env.kb.calls == 0 and env.rows.rows[drawing.id].status != "confirmed"


def test_confirm_knowledge_base_down_503_stays_unconfirmed(env):
    drawing = add_extracted(env.drawings)
    env.kb.error = KnowledgeBaseError("down")
    envelope(env.client.post(env.url(drawing, "/confirm")), 503, "KNOWLEDGE_BASE_UNAVAILABLE")
    assert env.client.get(env.url(drawing)).json()["status"] == "pending"
    assert env.drawings.drawings[drawing.id].status == "extracted"


# ── upload-config and CORS ───────────────────────────────────────────────────
def test_upload_config(env):
    body = env.client.get("/api/v1/upload-config").json()
    assert body["max_upload_mb"] == 25
    assert {".dwg", ".jpg", ".stp"} <= set(body["accepted_extensions"])


def test_cors_allows_only_configured_origins(env):
    headers = {"Access-Control-Request-Method": "PATCH"}
    ok = env.client.options("/api/v1/upload-config",
                            headers={**headers, "Origin": "http://localhost:3000"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"
    other = env.client.options("/api/v1/upload-config",
                               headers={**headers, "Origin": "http://evil.test"})
    assert "access-control-allow-origin" not in other.headers


# ── P1 gate on confirm ───────────────────────────────────────────────────────
def test_missing_p1_data_blocks_confirm_until_fixed(env):
    doc = sample_extraction()
    doc["material"][0]["grade"] = "STEEL"
    drawing = add_extracted(env.drawings, doc)
    state = env.client.get(env.url(drawing)).json()
    assert state["status"] == "blocked_missing_fields" and state["can_confirm"] is False
    assert state["missing_fields"] == []
    assert [(c["code"], c["item_id"], c["blocking"]) for c in state["checks"]] == [
        ("MATERIAL_GRADE_MISSING", "m1", True)]

    details = envelope(env.client.post(env.url(drawing, "/confirm")), 409, "P1_DATA_MISSING")
    assert [c["code"] for c in details["checks"]] == ["MATERIAL_GRADE_MISSING"]
    assert env.kb.calls == 0

    fixed = env.client.patch(env.url(drawing), json=replace("/material/0/grade", "C45")).json()
    assert fixed["checks"] == [] and fixed["can_confirm"] is True
    assert fixed["status"] == "pending"
    assert env.client.post(env.url(drawing, "/confirm")).status_code == 200


# ── Editing after confirmation ───────────────────────────────────────────────
def confirmed(env):
    drawing = add_extracted(env.drawings)
    body = env.client.post(env.url(drawing, "/confirm")).json()
    assert body["status"] == "confirmed" and body["confirmed_version"] == 1
    return drawing, body


def test_reopen_edit_and_confirm_stores_version_2(env):
    drawing, first = confirmed(env)
    reopened = env.client.post(env.url(drawing, "/reopen"),
                               json={"expected_revision": first["revision"]}).json()
    assert reopened["status"] == "pending" and reopened["confirmed_version"] == 1
    assert reopened["revision"] == first["revision"] + 1
    assert env.drawings.drawings[drawing.id].status == "verified"   # v1 stays valid

    body = replace("/dimensions/0/value", 26, reopened["revision"])
    # the text too: a value its own text does not show blocks confirmation (VALUE_NOT_IN_TEXT)
    body["operations"].append({"op": "replace", "path": "/dimensions/0/raw_text", "value": "Ø26 H7"})
    edited = env.client.patch(env.url(drawing), json=body).json()
    again = env.client.post(env.url(drawing, "/confirm"),
                            json={"expected_revision": edited["revision"]}).json()
    assert again["status"] == "confirmed" and again["confirmed_version"] == 2
    point = env.kb.points[uuid.UUID(again["verification_id"])]
    assert point["version"] == 2 and point["verified_json"]["dimensions"][0]["value"] == 26

    versions = env.client.get(env.url(drawing, "/versions")).json()
    assert [v["version"] for v in versions] == [2, 1]
    v1 = env.client.get(env.url(drawing, "/versions/1")).json()
    assert v1["verified_json"] == sample_extraction()
    envelope(env.client.get(env.url(drawing, "/versions/3")), 404, "VERSION_NOT_FOUND")


def test_discard_goes_back_to_the_latest_version(env):
    drawing, first = confirmed(env)
    reopened = env.client.post(env.url(drawing, "/reopen")).json()
    env.client.patch(env.url(drawing), json=replace("/dimensions/0/value", 99, reopened["revision"]))
    back = env.client.post(env.url(drawing, "/discard")).json()
    assert back["status"] == "confirmed" and back["confirmed_version"] == 1
    assert back["verified_json"] == sample_extraction()
    assert back["verified_at"] == first["verified_at"]
    assert env.kb.calls == 1                                          # knowledge base untouched


def test_reopen_and_discard_refused_in_the_wrong_state(env):
    drawing = add_extracted(env.drawings)
    env.client.get(env.url(drawing))
    envelope(env.client.post(env.url(drawing, "/reopen")), 409, "VERIFICATION_NOT_CONFIRMED")
    envelope(env.client.post(env.url(drawing, "/discard")), 409, "NOTHING_TO_DISCARD")
    drawing2, body = confirmed(env)
    envelope(env.client.post(env.url(drawing2, "/discard")), 409, "NOTHING_TO_DISCARD")
    envelope(env.client.post(env.url(drawing2, "/reopen"), json={"expected_revision": 99}),
             409, "STALE_REVISION")


def test_list_verifications_marks_reopened_ones(env):
    in_review = add_extracted(env.drawings)
    env.client.get(env.url(in_review))
    drawing, _ = confirmed(env)
    env.client.post(env.url(drawing, "/reopen"))
    rows = {r["drawing_id"]: r for r in env.client.get("/api/v1/verifications").json()}
    assert rows[str(drawing.id)]["editing"] is True
    assert rows[str(drawing.id)]["confirmed_version"] == 1
    assert rows[str(in_review.id)]["editing"] is False
    assert rows[str(in_review.id)]["confirmed_version"] is None
