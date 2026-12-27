"""
Module 2.5, Step 5: the part-model endpoints on the migrated + seeded test database, with a
fake structurer in place of Gemini. Run with RUN_LIVE_POSTGRES=1.
"""

import asyncio
import json
import threading
import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.schemas.part_model import PartFeatures, RejectedFeature
from app.services.extraction.errors import ModelError
from app.services.part_model.structuring import StructuringResult
from tests.logins import act_as
from tests.integration.shop_helpers import error

pytestmark = pytest.mark.usefixtures("tooling_db")

VERIFIED = {
    "material": [{"id": "m-1", "value": "AL 6061-T6"}],
    "dimensions": [
        {"id": "d-1", "value": 60, "unit": "mm"},
        {"id": "d-2", "value": 40, "unit": "mm"},
        {"id": "d-3", "value": 20, "unit": "mm"},
        {"id": "d-4", "value": 10, "unit": "mm"},
        {"id": "d-5", "value": 5, "unit": "mm"},
    ],
    "notes": [{"id": "n-1", "text": "BREAK ALL SHARP EDGES"}],
}
PART = {
    "material": {
        "material_code": "AL_6061_T6",
        "raw_text": "AL 6061-T6",
        "source_refs": ["material[0]"],
    },
    "bounding_box": {
        "x": 60,
        "y": 40,
        "z": 20,
        "source_refs": ["dimensions[0]", "dimensions[1]", "dimensions[2]"],
    },
    "features": [
        {
            "id": "F1",
            "type": "HOLE",
            "params": {"diameter": 10},
            "location": {"face": "top"},
            "source_refs": ["dimensions[3]"],
            "confidence": "high",
        },
        {
            "id": "F2",
            "type": "POCKET",
            "params": {"length": 20, "width": 10},
            "location": {"face": "unknown"},
            "source_refs": ["dimensions[4]"],
            "confidence": "medium",
        },
    ],
    "unassigned_facts": ["notes[0]"],
}
REJECTED = RejectedFeature(
    feature={"type": "SLOT", "source_refs": ["dimensions[9]"]},
    reasons=["source_ref dimensions[9] does not exist"],
)


def result(part=PART) -> StructuringResult:
    return StructuringResult(
        part=PartFeatures.model_validate(part),
        rejected_features=[REJECTED],
        notes=["a generation note"],
        model="fake-model",
        raw_output='{"features": ["as Gemini wrote it"]}',
        temperature=0.0,
    )


class FakeStructurer:
    """Stands in for Gemini. `error` makes it fail; `hold` makes it wait (thread events)."""

    def __init__(self) -> None:
        self.calls = 0
        self.error: Exception | None = None
        self.part = PART
        self.hold = False
        self.started = threading.Event()
        self.release = threading.Event()

    async def __call__(self, drawing, verified, aliases):
        self.calls += 1
        assert verified == VERIFIED  # the confirmed snapshot, not the editable draft
        assert aliases  # the tooling material_aliases table
        self.started.set()
        # at most 10 s: if the lock were broken, a second request would wait here too, and
        # the test should fail, not hang
        for _ in range(1000):
            if not self.hold or self.release.is_set():
                break
            await asyncio.sleep(0.01)
        if self.error:
            raise self.error
        return result(self.part)


@pytest.fixture
def fake():
    return FakeStructurer()


@pytest.fixture
def client(tooling_client, tooling_db, fake):
    """tooling_client with the part-model endpoints on the test database and the fake."""
    from app.main import app
    from app.services.part_model.repository import get_part_model_sessions
    from app.services.part_model.service import get_structurer

    engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.dependency_overrides[get_part_model_sessions] = lambda: sessions
    app.dependency_overrides[get_structurer] = lambda: fake
    try:
        yield tooling_client
    finally:
        app.dependency_overrides.pop(get_part_model_sessions, None)
        app.dependency_overrides.pop(get_structurer, None)


def make_drawing(db, *, verification_status="confirmed"):
    drawing_id, extraction_id, verification_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db.execute(
        "INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at) "
        "VALUES (%s, 'block.png', 'png', 'test', 'verified', now())",
        (drawing_id,),
    )
    db.execute(
        "INSERT INTO extractions (id, drawing_id, raw_json, checks_json, extracted_at) "
        "VALUES (%s, %s, '{}', '{}', now())",
        (extraction_id, drawing_id),
    )
    db.execute(
        "INSERT INTO verifications (id, drawing_id, extraction_id, verified_json, status, "
        "confirmed_version, verified_at, created_at, updated_at) "
        "VALUES (%s, %s, %s, %s, %s, 1, now(), now(), now())",
        (
            verification_id,
            drawing_id,
            extraction_id,
            json.dumps({**VERIFIED, "notes": []}),  # the editable draft differs from the snapshot
            verification_status,
        ),
    )
    db.execute(
        "INSERT INTO verification_versions (id, verification_id, version, verified_json, "
        "verified_at) VALUES (gen_random_uuid(), %s, 1, %s, now())",
        (verification_id, json.dumps(VERIFIED)),
    )
    return drawing_id


@pytest.fixture
def drawing(db):
    """A drawing with a confirmed verification (snapshot version 1). Removed afterwards."""
    drawing_id = make_drawing(db)
    yield drawing_id
    db.execute("DELETE FROM drawings WHERE id = %s", (drawing_id,))


def url(drawing_id, tail=""):
    return f"/api/v1/drawings/{drawing_id}/part-model{tail}"


def generate(client, drawing_id, body=None, status=201):
    resp = client.post(url(drawing_id), json=body)
    assert resp.status_code == status, resp.text
    return resp.json()


def patch(client, drawing_id, revision, *operations, status=200):
    resp = client.patch(
        url(drawing_id), json={"expected_revision": revision, "operations": list(operations)}
    )
    assert resp.status_code == status, resp.text
    return resp.json()


FIX_F2 = [
    {"op": "add", "path": "/features/1/params/depth", "value": 5},
    {"op": "replace", "path": "/features/1/location/face", "value": "top"},
]


# ── POST .../part-model ──────────────────────────────────────────────────────
def test_generate_stores_version_1_with_rejected_features_and_a_stock(client, drawing, fake):
    body = generate(client, drawing)
    assert fake.calls == 1
    assert (body["version"], body["revision"], body["verification_version"]) == (1, 1, 1)
    assert body["status"] == "blocked_missing_fields"
    assert body["rejected_features"] == [REJECTED.model_dump()]
    assert body["generation_notes"] == ["a generation note"]
    assert body["generation_model"] == "fake-model"
    assert [f["id"] for f in body["features_json"]["features"]] == ["F1", "F2"]
    # stock suggested from the catalogue: 60x40x20 + 3 mm per side -> the 75x50x30 block
    assert body["stock_suggestion"]["status"] == "suggested"
    assert body["stock_json"]["source"] == "suggested"
    assert body["stock_json"]["dimensions"] == {"x": 75, "y": 50, "z": 30, "unit": "mm"}
    assert [(i["code"], i["feature_id"]) for i in body["missing_fields"]] == [
        ("PARAM_MISSING", "F2"),
        ("FACE_UNKNOWN", "F2"),
    ]
    assert body["can_confirm"] is False
    assert "raw_output" not in body  # stored for tracing, not sent to the screen


def test_gemini_answer_is_stored_as_returned(client, db, drawing):
    """Part A 1: generation_json keeps Gemini's raw answer and the temperature."""
    generate(client, drawing)
    gen = db.execute(
        "SELECT generation_json FROM part_models WHERE drawing_id = %s", (drawing,)
    ).fetchone()[0]
    assert gen["raw_output"] == '{"features": ["as Gemini wrote it"]}'
    assert gen["temperature"] == 0.0


def test_generate_with_user_stock_suggests_nothing(client, drawing):
    stock = {
        "shape": "block",
        "dimensions": {"x": 70, "y": 50, "z": 30},
        "material_code": "AL_6061_T6",
        "source": "user",
    }
    body = generate(client, drawing, {"stock": stock})
    assert body["stock_suggestion"] is None
    assert body["stock_json"]["dimensions"] == {"x": 70, "y": 50, "z": 30, "unit": "mm"}

    unknown = {**stock, "material_code": "UNOBTAINIUM"}
    details = error(client.post(url(drawing), json={"stock": unknown}), 422, "UNKNOWN_MATERIAL")
    assert details == {"material_codes": ["UNOBTAINIUM"]}


def test_generate_needs_a_confirmed_verification(client, db, fake):
    reopened = make_drawing(db, verification_status="pending")
    try:
        details = error(client.post(url(reopened)), 409, "VERIFICATION_NOT_CONFIRMED")
        assert details == {"drawing_id": str(reopened)}
        error(client.post(url(uuid.uuid4())), 404, "DRAWING_NOT_FOUND")
        assert fake.calls == 0
    finally:
        db.execute("DELETE FROM drawings WHERE id = %s", (reopened,))


def test_a_failed_generation_leaves_the_previous_version_untouched(client, drawing, fake, db):
    first = generate(client, drawing)
    fake.error = ModelError("Gemini API error 503")
    error(client.post(url(drawing)), 503, "AI_UNAVAILABLE")
    assert client.get(url(drawing)).json() == {
        k: v for k, v in first.items() if k != "stock_suggestion"
    }
    assert (
        db.execute("SELECT count(*) FROM part_models WHERE drawing_id = %s", (drawing,)).fetchone()[
            0
        ]
        == 1
    )


def test_a_failed_generation_logs_why_and_answers_as_before(client, drawing, fake, monkeypatch):
    """The log says what failed (kind, type, message, code); the API answer is unchanged."""
    from google.genai import errors as genai_errors

    from app.services.part_model import service
    from app.services.part_model.failures import GenerationFailed, classify

    logged = []
    monkeypatch.setattr(
        service.logger, "error", lambda msg, extra=None: logged.append((msg, extra))
    )
    busy = genai_errors.ServerError(
        503, {"error": {"status": "UNAVAILABLE", "message": "overloaded"}}
    )
    fake.error = GenerationFailed("Gemini API error 503 (m): overloaded", classify(busy, "m"))
    details = error(client.post(url(drawing)), 503, "AI_UNAVAILABLE")
    assert details == {}
    ((msg, extra),) = logged
    assert msg == "Part-model generation failed"
    assert extra["failure"] == {"kind": "overload", "error_type": "ServerError",
                                "message": "overloaded", "http_code": 503,
                                "status": "UNAVAILABLE", "model": "m"}  # fmt: skip


def test_versions_are_never_reused_and_revisions_keep_counting(client, drawing):
    v1 = generate(client, drawing)
    v1 = patch(client, drawing, v1["revision"], *FIX_F2)
    confirmed = client.post(url(drawing, "/confirm"), json={}).json()
    assert (confirmed["version"], confirmed["status"], confirmed["revision"]) == (1, "confirmed", 3)

    v2 = generate(client, drawing)
    assert (v2["version"], v2["revision"]) == (2, 4)  # a stale client's revision never matches
    v3 = generate(client, drawing)
    assert (v3["version"], v3["revision"]) == (3, 5)
    assert client.get(url(drawing)).json()["version"] == 3


# ── one generation at a time ─────────────────────────────────────────────────
def test_a_second_generation_while_one_runs_is_refused(client, drawing, db, fake):
    """The lock is held by another connection (another worker or server process)."""
    key = f"part_model:{drawing}"
    db.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (key,))
    try:
        details = error(client.post(url(drawing)), 409, "GENERATION_IN_PROGRESS")
        assert details == {"drawing_id": str(drawing)}
        assert fake.calls == 0  # refused before calling Gemini
    finally:
        db.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))
    assert generate(client, drawing)["version"] == 1


def test_two_generate_requests_at_once(client, drawing, fake):
    """A real overlap: the first request is still 'waiting for Gemini' when the second
    arrives. The second gets 409 at once; the first finishes normally."""
    fake.hold = True
    first: dict = {}

    def run_first():
        first["resp"] = client.post(url(drawing))

    thread = threading.Thread(target=run_first)
    thread.start()
    try:
        assert fake.started.wait(10)
        error(client.post(url(drawing)), 409, "GENERATION_IN_PROGRESS")
        assert fake.calls == 1
    finally:
        fake.release.set()
        thread.join(30)
    assert first["resp"].status_code == 201, first["resp"].text
    assert first["resp"].json()["version"] == 1
    assert generate(client, drawing)["version"] == 2  # the lock was released


# ── GET .../part-model ───────────────────────────────────────────────────────
def test_get_returns_the_latest_version_with_rejected_features(client, drawing):
    error(client.get(url(drawing)), 404, "PART_MODEL_NOT_FOUND")
    error(client.get(url(uuid.uuid4())), 404, "DRAWING_NOT_FOUND")
    generate(client, drawing)
    body = client.get(url(drawing)).json()
    assert body["version"] == 1
    assert body["rejected_features"] == [REJECTED.model_dump()]
    assert [i["message"] for i in body["missing_fields"]] == [
        "F2 (POCKET): depth missing",
        "F2 (POCKET): face unknown - set it, or acknowledge that it is unknown",
    ]
    assert "stock_suggestion" not in body


# ── PATCH .../part-model ─────────────────────────────────────────────────────
def test_patch_edits_features_and_recomputes_the_gate(client, drawing):
    rev = generate(client, drawing)["revision"]
    body = patch(client, drawing, rev, *FIX_F2)
    assert body["status"] == "draft" and body["can_confirm"] is True
    assert body["revision"] == rev + 1
    f2 = body["features_json"]["features"][1]
    assert (f2["origin"], f2["user_edited"]) == ("generated", True)
    assert body["features_json"]["features"][0]["user_edited"] is False


def test_a_feature_added_by_patch_is_a_user_feature_and_is_gated(client, drawing):
    rev = generate(client, drawing)["revision"]
    body = patch(
        client,
        drawing,
        rev,
        *FIX_F2,
        {
            "op": "add",
            "path": "/features/-",
            "value": {
                "id": "F1",
                "origin": "generated",
                "type": "SLOT",
                "params": {"width": 8},
                "location": {"face": "unknown"},
                "source_refs": ["notes[0]"],
                "confidence": "low",
            },
        },
    )
    added = body["features_json"]["features"][2]
    assert (added["id"], added["origin"], added["user_edited"]) == ("F3", "user", False)
    assert body["features_json"]["unassigned_facts"] == []  # notes[0] is now used
    assert [(i["code"], i["feature_id"], i["param"]) for i in body["missing_fields"]] == [
        ("PARAM_MISSING", "F3", "depth"),
        ("PARAM_MISSING", "F3", "length"),
        ("FACE_UNKNOWN", "F3", None),
    ]
    assert body["status"] == "blocked_missing_fields"


def test_patch_refusals(client, drawing):
    rev = generate(client, drawing)["revision"]
    error(
        client.patch(url(drawing), json={"expected_revision": rev + 5, "operations": FIX_F2}),
        409,
        "STALE_REVISION",
    )
    for op in (
        {"op": "replace", "path": "/features/0/origin", "value": "user"},
        {"op": "replace", "path": "/features", "value": []},
        {"op": "replace", "path": "/unassigned_facts", "value": []},
        {"op": "remove", "path": "/features/7"},
    ):
        error(
            client.patch(url(drawing), json={"expected_revision": rev, "operations": [op]}),
            422,
            "INVALID_PATCH",
        )
    bad = [{"op": "replace", "path": "/features/0/params/diameter", "value": "10"}]
    error(
        client.patch(url(drawing), json={"expected_revision": rev, "operations": bad}),
        422,
        "SCHEMA_VALIDATION_FAILED",
    )
    ref = [{"op": "add", "path": "/features/0/source_refs/-", "value": "dimensions[42]"}]
    assert error(
        client.patch(url(drawing), json={"expected_revision": rev, "operations": ref}),
        422,
        "UNKNOWN_SOURCE_REF",
    ) == {"source_refs": ["dimensions[42]"]}
    mat = [{"op": "replace", "path": "/material/material_code", "value": "UNOBTAINIUM"}]
    error(
        client.patch(url(drawing), json={"expected_revision": rev, "operations": mat}),
        422,
        "UNKNOWN_MATERIAL",
    )
    assert client.get(url(drawing)).json()["revision"] == rev  # nothing was written


def test_editing_the_stock_makes_it_user_stock(client, drawing):
    rev = generate(client, drawing)["revision"]
    body = patch(
        client, drawing, rev, {"op": "replace", "path": "/stock/dimensions/x", "value": 61}
    )
    stock = body["stock_json"]
    assert (stock["source"], stock["catalog_id"], stock["allowance_per_side_mm"]) == (
        "user",
        None,
        None,
    )
    assert body["stock_json"]["dimensions"]["x"] == 61


# ── POST .../part-model/stock-suggestion ─────────────────────────────────────
def test_stock_suggestion_stores_the_suggested_stock(client, drawing):
    rev = generate(client, drawing)["revision"]
    rev = patch(client, drawing, rev, {"op": "remove", "path": "/stock"})["revision"]
    resp = client.post(url(drawing, "/stock-suggestion"), json={"allowance_per_side_mm": 10})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["stock_suggestion"]["status"] == "suggested"
    # 60x40x20 + 10 per side = 80x60x40 -> the 100x75x40 block (75x50x30 at the default 3)
    assert body["stock_json"]["dimensions"] == {"x": 100, "y": 75, "z": 40, "unit": "mm"}
    assert body["stock_json"]["allowance_per_side_mm"] == 10
    assert body["revision"] == rev + 1

    error(
        client.post(url(drawing, "/stock-suggestion"), json={"expected_revision": rev}),
        409,
        "STALE_REVISION",
    )


def test_no_stock_fits_leaves_the_draft_unchanged(client, drawing):
    rev = generate(client, drawing)["revision"]
    resp = client.post(url(drawing, "/stock-suggestion"), json={"allowance_per_side_mm": 50})
    body = resp.json()
    assert body["stock_suggestion"]["status"] == "no_stock_fits"
    assert body["stock_suggestion"]["reason"]
    assert body["revision"] == rev


# ── POST .../part-model/confirm ──────────────────────────────────────────────
def test_confirm_lists_every_issue_then_confirms_once(client, drawing, db):
    rev = generate(client, drawing)["revision"]
    rev = patch(
        client,
        drawing,
        rev,
        {"op": "remove", "path": "/stock"},
        {"op": "replace", "path": "/material/material_code", "value": None},
    )["revision"]
    details = error(client.post(url(drawing, "/confirm"), json={}), 409, "PART_MODEL_INCOMPLETE")
    assert [(i["code"], i["feature_id"]) for i in details["issues"]] == [
        ("MATERIAL_MISSING", None),
        ("PARAM_MISSING", "F2"),
        ("FACE_UNKNOWN", "F2"),
        ("STOCK_MISSING", None),
    ]

    rev = patch(
        client,
        drawing,
        rev,
        *FIX_F2,
        {"op": "replace", "path": "/material/material_code", "value": "AL_6061_T6"},
    )["revision"]
    rev = client.post(url(drawing, "/stock-suggestion"), json={}).json()["revision"]
    act_as("planner")
    resp = client.post(url(drawing, "/confirm"), json={"expected_revision": rev})
    assert resp.status_code == 200, resp.text
    confirmed = resp.json()
    assert (confirmed["status"], confirmed["confirmed_by"], confirmed["can_confirm"]) == (
        "confirmed",
        "planner",
        False,
    )
    assert confirmed["confirmed_at"]

    again = client.post(url(drawing, "/confirm"), json={"expected_revision": 1})
    assert again.status_code == 200 and again.json() == confirmed  # idempotent

    # a confirmed part model is final
    error(
        client.patch(
            url(drawing), json={"expected_revision": confirmed["revision"], "operations": FIX_F2}
        ),
        409,
        "PART_MODEL_CONFIRMED",
    )
    error(client.post(url(drawing, "/stock-suggestion"), json={}), 409, "PART_MODEL_CONFIRMED")
    assert (
        db.execute("SELECT status FROM part_models WHERE drawing_id = %s", (drawing,)).fetchone()[0]
        == "confirmed"
    )


def test_confirm_with_a_stale_revision(client, drawing):
    rev = generate(client, drawing)["revision"]
    rev = patch(client, drawing, rev, *FIX_F2)["revision"]
    details = error(
        client.post(url(drawing, "/confirm"), json={"expected_revision": rev - 1}),
        409,
        "STALE_REVISION",
    )
    assert details["current"]["revision"] == rev
    error(client.post(url(uuid.uuid4(), "/confirm"), json={}), 404, "DRAWING_NOT_FOUND")


# ── races the service's own checks cannot see ────────────────────────────────
def run_repo(tooling_db, call):
    """`call(repo)` on its own engine and event loop."""
    from app.services.part_model.repository import PartModelRepository

    async def go():
        engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
        try:
            return await call(
                PartModelRepository(async_sessionmaker(engine, expire_on_commit=False))
            )
        finally:
            await engine.dispose()

    return asyncio.run(go())


def test_an_edit_that_lost_a_race_is_not_written(client, drawing, tooling_db):
    """The service checks the revision first; the UPDATE checks it again, for an edit that
    lands between that check and the write (it must not overwrite the other edit)."""
    first = generate(client, drawing)
    rev = patch(client, drawing, first["revision"], *FIX_F2)["revision"]
    stale = run_repo(
        tooling_db,
        lambda repo: repo.update_draft(
            uuid.UUID(first["part_model_id"]),
            expected_revision=first["revision"],
            features_json=first["features_json"],
            stock_json=None,
            status="draft",
        ),
    )
    assert stale is None
    late_confirm = run_repo(
        tooling_db,
        lambda repo: repo.confirm(
            uuid.UUID(first["part_model_id"]),
            expected_revision=first["revision"],
            confirmed_by=None,
        ),
    )
    assert late_confirm is None
    current = client.get(url(drawing)).json()
    assert (current["revision"], current["status"]) == (rev, "draft")
    assert current["stock_json"] is not None


def test_an_edit_racing_a_confirm_is_not_written(client, drawing, tooling_db):
    rev = generate(client, drawing)["revision"]
    rev = patch(client, drawing, rev, *FIX_F2)["revision"]
    confirmed = client.post(url(drawing, "/confirm"), json={}).json()
    # an edit that passed the service's check just before the confirm committed
    for expected in (rev, confirmed["revision"]):
        row = run_repo(
            tooling_db,
            lambda repo, e=expected: repo.update_draft(
                uuid.UUID(confirmed["part_model_id"]),
                expected_revision=e,
                features_json=confirmed["features_json"],
                stock_json=None,
                status="draft",
            ),
        )
        assert row is None
    assert client.get(url(drawing)).json() == confirmed


# ── turned part: the user picks an unclear turning axis ──────────────────────
TURNED = {
    "material": {"material_code": "AL_6061_T6", "source_refs": ["material[0]"]},
    # 20 vs 20.01: no two sides equal, so the diameter is not clear
    "bounding_box": {"x": 20, "y": 20.01, "z": 60, "source_refs": ["dimensions[0]"]},
    "features": [
        {
            "id": "F1",
            "type": "OD_CYLINDER",
            "params": {"diameter": 20, "length": 60},
            "location": {
                "face": "unknown",
                "axial_position": {"from_end": "left", "distance_mm": 0},
            },
            "source_refs": ["dimensions[0]"],
            "confidence": "high",
        },
        {
            "id": "F2",
            "type": "CHAMFER_EDGE",
            "params": {"size": 1},
            "location": {
                "face": "unknown",
                "axial_position": {"from_end": "right", "distance_mm": 0},
            },
            "source_refs": ["notes[0]"],
            "confidence": "medium",
        },
    ],
}


def test_an_unclear_turning_axis_is_picked_by_the_user(client, drawing, fake):
    fake.part = TURNED
    body = generate(client, drawing)
    assert body["stock_json"] is None
    assert body["stock_suggestion"]["status"] == "missing_input"
    assert body["stock_suggestion"]["reason"].startswith("Turning axis unclear: no two")
    assert any(
        n.startswith("Stock not suggested: Turning axis unclear") for n in body["generation_notes"]
    )
    # the chamfer is placed by its axial position: no face issue on a round part
    assert [i["code"] for i in body["missing_fields"]] == ["TURNING_AXIS_UNCLEAR", "STOCK_MISSING"]

    rev = patch(
        client,
        drawing,
        body["revision"],
        {"op": "add", "path": "/bounding_box/turning_axis", "value": "z"},
    )["revision"]
    resp = client.post(url(drawing, "/stock-suggestion"), json={"expected_revision": rev})
    picked = resp.json()
    # diameter 20.01 (the larger of x / y) + 3 per side = 26.01 -> the 40 mm bar, not 25
    assert picked["stock_json"]["dimensions"] == {"diameter": 40, "length": 150, "unit": "mm"}
    # this made-up part cites few facts: the required ones it leaves out block until each is
    # assigned or set aside (computed on the first edit; the fake skips generation's checks)
    left = [i["source_ref"] for i in picked["missing_fields"]]
    assert {i["code"] for i in picked["missing_fields"]} == {"UNASSIGNED_FACT"} and left
    aside = [
        {"op": "add", "path": "/set_aside/-", "value": {"ref": r, "reason": "test: not used"}}
        for r in left
    ]
    done = patch(client, drawing, picked["revision"], *aside)
    assert done["missing_fields"] == [] and done["can_confirm"] is True


# ── GET /stock ───────────────────────────────────────────────────────────────
def test_list_stock(client):
    resp = client.get("/api/v1/stock")
    assert resp.status_code == 200
    assert len(resp.json()) == 20
    bars = client.get("/api/v1/stock", params={"material_code": "EN8_C40"}).json()
    assert [b["dimensions"] for b in bars] in (
        [
            {"diameter": 40, "length": 200, "unit": "mm"},
            {"diameter": 63, "length": 250, "unit": "mm"},
        ],
        [
            {"diameter": 63, "length": 250, "unit": "mm"},
            {"diameter": 40, "length": 200, "unit": "mm"},
        ],
    )
    plates = client.get("/api/v1/stock", params={"shape": "plate"}).json()
    assert {p["shape"] for p in plates} == {"plate"} and len(plates) == 4


# ── GET /part-model/vocabulary (Step 6) ─────────────────────────────────────
def test_vocabulary_lists_feature_types_faces_and_tooling_materials(client, db):
    resp = client.get("/api/v1/part-model/vocabulary")
    assert resp.status_code == 200
    body = resp.json()
    types = {t["code"]: t for t in body["feature_types"]}
    assert len(types) == 21
    assert types["POCKET"] == {
        "code": "POCKET",
        "name": "Pocket (closed)",
        "rotational": False,
        "required_params": ["length", "width", "depth"],
        "optional_params": ["corner_radius", "ra", "floor_ra"],
    }
    assert types["OD_CYLINDER"]["rotational"] is True
    assert body["faces"] == ["top", "bottom", "front", "back", "left", "right", "unknown"]
    codes = [m["material_code"] for m in body["materials"]]
    in_db = {r[0] for r in db.execute("SELECT material_code FROM materials").fetchall()}
    assert set(codes) == in_db and len(codes) == len(in_db)
    assert "EN8_C40" in codes
