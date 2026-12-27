"""
Module 4, Phase D on the migrated + seeded test database, through the API: saved plans,
versions, edits, approval, discard, the change flags (A1, B1) and the table itself
(migration 0008: constraints, the trigger, the ORM model, upgrade / downgrade).
Skipped when Postgres cannot be reached (see tests/conftest.py).
"""

import asyncio
import json
import uuid

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.testclient import TestClient

import app.models.drawing
import app.models.part_model
import app.models.process_plan
import app.models.verification  # noqa: F401
from alembic import command
from tests.logins import act_as
from app.core.db import Base
from app.db.tooling import include_object
from tests.integration.test_process_plan_db import PART, STOCK, _insert

ROW_SQL = "SELECT row_to_json(p)::text FROM process_plans p WHERE drawing_id = %s AND version = %s"


@pytest.fixture
def client(tooling_db):
    from app.core import db as core_db
    from app.main import app
    from app.services.process_plan.repository import get_process_plan_sessions

    engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.dependency_overrides[get_process_plan_sessions] = lambda: sessions
    try:
        with TestClient(app) as c:
            yield c
            c.portal.call(core_db.engine.dispose)
    finally:
        app.dependency_overrides.pop(get_process_plan_sessions, None)
        asyncio.run(engine.dispose())


@pytest.fixture
def drawing(db):
    """A drawing with a confirmed verification and part model v1 (the THREADED_HOLE part).
    Removed afterwards: approved and discarded plans refuse deletes, so the trigger is
    switched off for the cleanup only."""
    drawing_id, extraction_id, verification_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db.execute(
        "INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at) "
        "VALUES (%s, 'part.png', 'png', 'test', 'verified', now())",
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
        "VALUES (%s, %s, %s, '{}', 'confirmed', 1, now(), now(), now())",
        (verification_id, drawing_id, extraction_id),
    )
    db.execute(
        "INSERT INTO verification_versions (id, verification_id, version, verified_json, "
        "verified_at) VALUES (gen_random_uuid(), %s, 1, '{}', now())",
        (verification_id,),
    )
    pair = (drawing_id, verification_id)
    _insert(db, pair, 1, confirmed=True)
    yield pair
    with db.transaction():
        db.execute("ALTER TABLE process_plans DISABLE TRIGGER process_plans_final_is_final")
        db.execute("DELETE FROM drawings WHERE id = %s", (drawing_id,))
        db.execute("ALTER TABLE process_plans ENABLE TRIGGER process_plans_final_is_final")


def url(drawing, tail=""):
    return f"/api/v1/drawings/{drawing[0]}/process-plan{tail}"


def create(client, drawing, **body):
    r = client.post(url(drawing), json=body or None)
    assert r.status_code == 201, r.text
    return r.json()


def approve(client, drawing, plan, by="asha"):
    act_as(by)
    r = client.post(
        url(drawing, "/approve"),
        json={"version": plan["version"], "expected_revision": plan["revision"],
              "acknowledged": [i["id"] for i in plan["review_items"]]},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    return r.json()


def edit(client, drawing, plan, *edits, by="asha"):
    act_as(by)
    return client.patch(
        url(drawing),
        json={"version": plan["version"], "expected_revision": plan["revision"],
              "edits": list(edits)},
    )  # fmt: skip


def code(r):
    return (r.status_code, r.json()["error"]["code"])


def steps(plan):
    return [(s["step_no"], s["step_key"], s["operation"]) for s in plan["plan"]["steps"]]


# ── create and read ──────────────────────────────────────────────────────────
def test_a_new_plan_is_a_draft_that_records_what_it_was_planned_from(client, drawing):
    act_as("asha")
    plan = create(client, drawing)
    assert (plan["version"], plan["status"], plan["revision"], plan["based_on_version"]) == (
        1, "draft", 1, None
    )  # fmt: skip
    assert (plan["part_model_version"], plan["shop_code"]) == (1, "DEV-SHARED")
    assert plan["plan"]["part_model_version"] == 1 and plan["created_by"] == "asha"
    assert plan["planned_at"].endswith("+05:30")
    assert steps(plan) == [
        (10, "F1.1", "SPOT_DRILL"), (20, "F1.2", "DRILL"), (30, "F1.3", "COUNTERSINK"),
        (40, "F1.4", "TAP"),
    ]  # fmt: skip
    assert [s["tolerance"] for s in plan["plan"]["steps"]] == [None] * 4  # PART has none
    assert plan["part_model_outdated"] is False and plan["live_statuses"] == {}
    assert {i["where"] for i in plan["review_items"]} == {"plan"}  # machine + stock warnings
    assert client.get(url(drawing)).json() == plan


def test_one_draft_per_drawing(client, drawing):
    create(client, drawing)
    r = client.post(url(drawing))
    assert code(r) == (409, "PLAN_DRAFT_EXISTS")
    assert r.json()["error"]["details"]["draft_version"] == 1


def test_read_errors(client, drawing):
    assert code(client.get(url(drawing))) == (404, "PROCESS_PLAN_NOT_FOUND")
    assert code(client.get(url(drawing, "/versions"))) == (404, "PROCESS_PLAN_NOT_FOUND")
    assert code(client.get(url(drawing, "/versions/1"))) == (404, "PROCESS_PLAN_NOT_FOUND")
    create(client, drawing)
    assert code(client.get(url(drawing, "/versions/7"))) == (404, "PLAN_VERSION_NOT_FOUND")
    nowhere = (uuid.uuid4(),)
    assert code(client.get(url(nowhere))) == (404, "DRAWING_NOT_FOUND")
    assert code(client.post(url(nowhere))) == (404, "DRAWING_NOT_FOUND")


def test_create_passes_on_the_planning_errors(client, drawing, db):
    r = client.post(url(drawing), json={"shop_code": "NO-SUCH-SHOP"})
    assert code(r) == (404, "SHOP_NOT_FOUND")
    db.execute("DELETE FROM part_models WHERE drawing_id = %s", (drawing[0],))
    assert code(client.post(url(drawing))) == (404, "PART_MODEL_NOT_FOUND")
    _insert(db, drawing, 1, confirmed=False)
    assert code(client.post(url(drawing))) == (409, "PART_MODEL_NOT_CONFIRMED")


# ── approval ─────────────────────────────────────────────────────────────────
def test_approval_needs_every_review_item_and_saves_what_was_acknowledged(client, drawing):
    plan = create(client, drawing)
    items = plan["review_items"]
    body = {"version": 1, "expected_revision": 1,
            "acknowledged": [items[0]["id"]]}  # fmt: skip
    r = client.post(url(drawing, "/approve"), json=body)
    assert code(r) == (409, "REVIEW_NOT_ACKNOWLEDGED")
    assert r.json()["error"]["details"]["missing"] == items[1:]
    assert client.get(url(drawing)).json()["status"] == "draft"

    approved = approve(client, drawing, plan)
    assert (approved["status"], approved["revision"]) == ("approved", 2)
    a = approved["approval"]
    assert a["approved_by"] == "asha"
    assert [(x["id"], x["where"], x["text"]) for x in a["acknowledged"]] == [
        (i["id"], i["where"], i["text"]) for i in items
    ]
    assert {x["acknowledged_at"] for x in a["acknowledged"]} == {a["approved_at"]}

    again = client.post(url(drawing, "/approve"), json={**body, "expected_revision": 2})
    assert code(again) == (409, "PLAN_NOT_DRAFT")


def test_a_plan_with_no_review_items_is_approved_without_acknowledgements(client, drawing, db):
    from app.schemas.process_plan import PlanDocument

    plan = create(client, drawing)
    doc = PlanDocument.model_validate(plan["plan"]).model_copy(update={"warnings": []})
    db.execute(
        "UPDATE process_plans SET plan_json = %s WHERE drawing_id = %s",
        (doc.model_dump_json(), drawing[0]),
    )
    assert client.get(url(drawing)).json()["review_items"] == []
    r = client.post(
        url(drawing, "/approve"),
        json={"version": 1, "expected_revision": 1},
    )
    assert r.status_code == 200 and r.json()["approval"]["acknowledged"] == []


def test_a_plan_from_an_older_part_model_must_be_acknowledged(client, drawing, db):
    """Change 4 (A1): part model v2 is confirmed after the plan was made from v1."""
    plan = create(client, drawing)
    _insert(db, drawing, 2, confirmed=True)
    now = client.get(url(drawing)).json()
    assert (now["part_model_outdated"], now["latest_part_model_version"]) == (True, 2)
    outdated = now["review_items"][0]
    assert outdated["where"] == "part_model"
    assert outdated["text"].startswith("Planned from part model v1, but v2 is now confirmed")
    r = client.post(
        url(drawing, "/approve"),
        json={"version": 1, "expected_revision": 1,
              "acknowledged": [i["id"] for i in plan["review_items"]]},
    )  # fmt: skip
    assert code(r) == (409, "REVIEW_NOT_ACKNOWLEDGED")
    assert r.json()["error"]["details"]["missing"] == [outdated]
    approved = approve(client, drawing, now)
    assert approved["approval"]["acknowledged"][0]["where"] == "part_model"
    assert approved["part_model_version"] == 1  # nothing was planned again


# ── versions ─────────────────────────────────────────────────────────────────
def test_editing_an_approved_plan_creates_v2_and_leaves_v1_unchanged(client, drawing, db):
    v1 = approve(client, drawing, create(client, drawing))
    before = db.execute(ROW_SQL, (drawing[0], 1)).fetchone()[0]

    r = edit(client, drawing, v1, {"op": "move", "step": "F1.4", "before": "F1.2"})
    assert r.status_code == 200, r.text
    v2 = r.json()
    assert (v2["version"], v2["status"], v2["based_on_version"], v2["revision"]) == (
        2, "draft", 1, 1
    )  # fmt: skip
    assert steps(v2)[1] == (20, "F1.4", "TAP")
    assert v2["plan"]["edit_warnings"][0].startswith(
        "Step 20 (tapping (cutting tap), F1) now comes before"
    )
    assert [e["op"] for e in v2["edit_log"]] == ["move"]

    assert db.execute(ROW_SQL, (drawing[0], 1)).fetchone()[0] == before
    v1_now = client.get(url(drawing, "/versions/1")).json()
    assert (v1_now["status"], steps(v1_now)) == ("approved", steps(v1))
    assert v1_now["plan"] == v1["plan"] and v1_now["approval"] == v1["approval"]
    assert client.get(url(drawing)).json()["version"] == 2

    for sql in ("UPDATE process_plans SET revision = 99", "DELETE FROM process_plans"):
        with pytest.raises(
            psycopg.errors.IntegrityConstraintViolation, match="cannot be changed or deleted"
        ):
            db.execute(f"{sql} WHERE drawing_id = %s AND version = 1", (drawing[0],))
    assert db.execute(ROW_SQL, (drawing[0], 1)).fetchone()[0] == before


def test_an_approved_plan_with_a_draft_or_not_the_latest_cannot_be_edited(client, drawing):
    v1 = approve(client, drawing, create(client, drawing))
    move = {"op": "move", "step": "F1.1", "after": "F1.2"}
    v2 = edit(client, drawing, v1, move).json()
    assert code(edit(client, drawing, v1, move)) == (409, "PLAN_DRAFT_EXISTS")
    approve(client, drawing, v2)
    assert code(edit(client, drawing, v1, move)) == (409, "NOT_LATEST_VERSION")


def test_discard_keeps_the_row_and_its_number_is_never_reused(client, drawing, db):
    """Change 1: discarded, not deleted; a discarded draft is not a draft."""
    v1 = approve(client, drawing, create(client, drawing))
    v2 = edit(client, drawing, v1, {"op": "delete", "step": "F1.3"}).json()
    act_as("ravi")
    r = client.post(url(drawing, "/discard"),
                    json={"version": 2, "expected_revision": v2["revision"]})  # fmt: skip
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["discarded_by"]) == ("discarded", "ravi")
    assert r.json()["discarded_at"] is not None
    assert db.execute(
        "SELECT version, status FROM process_plans WHERE drawing_id = %s ORDER BY 1", (drawing[0],)
    ).fetchall() == [(1, "approved"), (2, "discarded")]
    assert client.get(url(drawing)).json()["version"] == 1  # the latest not discarded

    with pytest.raises(
        psycopg.errors.IntegrityConstraintViolation, match="cannot be changed or deleted"
    ):
        db.execute("UPDATE process_plans SET status = 'draft' WHERE drawing_id = %s AND "
                   "version = 2", (drawing[0],))  # fmt: skip
    v3 = edit(client, drawing, v1, {"op": "delete", "step": "F1.3"}).json()  # no draft now
    assert (v3["version"], v3["based_on_version"]) == (3, 1)
    assert code(client.post(url(drawing))) == (409, "PLAN_DRAFT_EXISTS")
    client.post(url(drawing, "/discard"), json={"version": 3, "expected_revision": 1})
    assert create(client, drawing)["version"] == 4
    assert [(v["version"], v["status"]) for v in client.get(url(drawing, "/versions")).json()] == [
        (1, "approved"), (2, "discarded"), (3, "discarded"), (4, "draft"),
    ]  # fmt: skip


def test_discard_errors(client, drawing):
    v1 = create(client, drawing)
    approve(client, drawing, v1)
    body = {"version": 1, "expected_revision": 2}
    assert code(client.post(url(drawing, "/discard"), json=body)) == (409, "NOTHING_TO_DISCARD")
    v2 = edit(client, drawing, {**v1, "revision": 2}, {"op": "delete", "step": "F1.1"}).json()
    assert code(client.post(url(drawing, "/discard"), json=body)) == (409, "PLAN_NOT_DRAFT")
    stale = {"version": 2, "expected_revision": v2["revision"] + 5}
    assert code(client.post(url(drawing, "/discard"), json=stale)) == (409, "STALE_REVISION")
    assert code(client.post(url(drawing, "/discard"), json={"version": 9, "expected_revision": 1})) == (
        404, "PLAN_VERSION_NOT_FOUND"
    )  # fmt: skip


# ── edits ────────────────────────────────────────────────────────────────────
def test_a_draft_is_edited_in_place_and_stale_revisions_are_refused(client, drawing):
    plan = create(client, drawing)
    r = edit(client, drawing, plan, {"op": "delete", "step": "F1.2"})
    assert r.status_code == 200
    after = r.json()
    assert (after["version"], after["revision"]) == (1, 2)
    assert steps(after) == [(10, "F1.1", "SPOT_DRILL"), (20, "F1.3", "COUNTERSINK"),
                            (30, "F1.4", "TAP")]  # fmt: skip
    assert after["plan"]["deleted_steps"][0]["deleted_by"] == "asha"
    log = after["edit_log"][0]
    assert (log["op"], log["step"], log["by"]) == ("delete", "F1.2", "asha")
    assert log["warnings_raised"] == after["plan"]["edit_warnings"]
    assert (
        "Drilling (machining centre) for F1 was deleted, but the method does not mark it as "
        "optional." in log["warnings_raised"]
    )
    edit_items = [i for i in after["review_items"] if i["where"] == "edit"]
    assert [i["text"] for i in edit_items] == after["plan"]["edit_warnings"]

    r = edit(client, drawing, plan, {"op": "delete", "step": "F1.1"})  # revision 1 again
    assert code(r) == (409, "STALE_REVISION")
    assert r.json()["error"]["details"]["revision"] == 2


def test_a_batch_of_edits_is_applied_together_or_not_at_all(client, drawing):
    plan = create(client, drawing)
    r = edit(client, drawing, plan,
             {"op": "delete", "step": "F1.1"},
             {"op": "change_tool", "step": "F1.2", "tool_code": "NO-SUCH-TOOL"})  # fmt: skip
    assert code(r) == (422, "UNKNOWN_TOOL")
    assert client.get(url(drawing)).json() == plan
    r = edit(client, drawing, plan,
             {"op": "delete", "step": "F1.1"}, {"op": "move", "step": "F1.1", "before": "F1.4"})  # fmt: skip
    assert code(r) == (404, "STEP_NOT_FOUND") and r.json()["error"]["details"]["deleted"]
    assert client.get(url(drawing)).json() == plan
    r = edit(client, drawing, plan,
             {"op": "move", "step": "F1.4", "before": "F1.2"}, {"op": "delete", "step": "F1.3"})  # fmt: skip
    assert r.status_code == 200
    assert [e["op"] for e in r.json()["edit_log"]] == ["move", "delete"]
    assert steps(r.json()) == [(10, "F1.1", "SPOT_DRILL"), (20, "F1.4", "TAP"),
                               (30, "F1.2", "DRILL")]  # fmt: skip


def test_bad_edit_requests(client, drawing):
    plan = create(client, drawing)
    for bad in ({"op": "move", "step": "F1.1"}, {"op": "rename", "step": "F1.1"},
                {"op": "delete", "step": "F1.1", "extra": 1}):  # fmt: skip
        assert edit(client, drawing, plan, bad).status_code == 422
    r = edit(client, drawing, plan, {"op": "move", "step": "F1.1", "before": "F1.2", "setup_no": 9})
    assert code(r) == (422, "INVALID_EDIT")
    r = client.patch(url(drawing), json={"version": 1, "expected_revision": 1, "edits": []})
    assert r.status_code == 422
    r = client.patch(url(drawing), json={"version": 5, "expected_revision": 1,
                                         "edits": [{"op": "delete", "step": "F1.1"}]})  # fmt: skip
    assert code(r) == (404, "PLAN_VERSION_NOT_FOUND")


def test_change_tool_rechecks_the_status_now_and_warns(client, drawing):
    plan = create(client, drawing)
    r = edit(client, drawing, plan,
             {"op": "change_tool", "step": "F1.2", "tool_code": "DRL-HM-3XD-10.00"})  # fmt: skip
    assert r.status_code == 200, r.text
    step = next(s for s in r.json()["plan"]["steps"] if s["step_key"] == "F1.2")
    assert (step["tool"]["tool_code"], step["status"], step["edited"]) == (
        "DRL-HM-3XD-10.00", "outsource", True
    )  # fmt: skip
    assert step["status_checked_at"] is not None
    assert step["tool_warnings"] == [
        (
            "DRL-HM-3XD-10.00 does not fit this step. It needs 6.8 mm: tap drill for M8, cutting "
            "tap (metric thread table): 6.8."
        ),
        "DRL-HM-3XD-10.00 is not owned in shop DEV-SHARED (outsource).",
    ]
    assert [i["text"] for i in r.json()["review_items"] if i["where"] == "step:F1.2"] == (
        step["tool_warnings"]
    )
    plan = r.json()
    r = edit(client, drawing, plan,
             {"op": "change_tool", "step": "F1.2", "tool_code": "REAM-HSSE-H7-10.00"})  # fmt: skip
    step = next(s for s in r.json()["plan"]["steps"] if s["step_key"] == "F1.2")
    assert step["tool_warnings"][0].startswith(
        "REAM-HSSE-H7-10.00 is a machine reamer, but drilling (machining centre) uses: "
    )


# ── B1 / E7: availability changes ────────────────────────────────────────────
def test_availability_change_is_flagged_with_live_statuses_not_saved(client, drawing, db, shop):
    db.execute(
        "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available) "
        "VALUES (%s, 'DRL-HM-3XD-06.80', 1, 1)",
        (shop,),
    )
    plan = create(client, drawing, shop_code=shop)
    drill = next(s for s in plan["plan"]["steps"] if s["step_key"] == "F1.2")
    assert (drill["tool"]["tool_code"], drill["status"]) == ("DRL-HM-3XD-06.80", "ready")
    assert plan["availability_changed_at"] is None

    # a removal leaves no inventory row; Module 3 records it as an inventory event (E7)
    db.execute("DELETE FROM shop_tool_inventory WHERE shop_code = %s", (shop,))
    db.execute(
        "INSERT INTO inventory_events (event_id, shop_code, item_kind, item_code, action, "
        "changed_by, changed_at) VALUES (gen_random_uuid(), %s, 'tool', 'DRL-HM-3XD-06.80', "
        "'removed', 'test', now() + interval '1 second')",
        (shop,),
    )
    now = client.get(url(drawing)).json()
    assert now["availability_changed_at"] is not None
    assert now["live_statuses"]["F1.2"] == "outsource"
    saved = next(s for s in now["plan"]["steps"] if s["step_key"] == "F1.2")
    assert saved["status"] == "ready" and now["revision"] == plan["revision"]


def test_availability_as_of_counts_removals(tooling_db, db, shop):
    from tests.integration.test_process_plan_db import _call

    db.execute(
        "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available, "
        "availability_updated_at) VALUES (%s, 'DRL-HM-3XD-06.80', 1, 1, '2026-01-01T00:00Z')",
        (shop,),
    )
    first = _call(tooling_db, lambda repo: repo.availability_as_of(shop))
    db.execute("DELETE FROM shop_tool_inventory WHERE shop_code = %s", (shop,))
    db.execute(
        "INSERT INTO inventory_events (event_id, shop_code, item_kind, item_code, action, "
        "changed_by, changed_at) VALUES (gen_random_uuid(), %s, 'tool', 'DRL-HM-3XD-06.80', "
        "'removed', 'test', '2026-02-01T00:00Z')",
        (shop,),
    )
    after = _call(tooling_db, lambda repo: repo.availability_as_of(shop))
    assert first.isoformat().startswith("2026-01-01") and after > first
    assert after.isoformat().startswith("2026-02-01")


# ── names (migration 0013) ───────────────────────────────────────────────────
NAME_ROWS = (
    "SELECT p.version, n.name FROM process_plan_names n JOIN process_plans p ON p.id = n.plan_id "
    "WHERE p.drawing_id = %s ORDER BY 1"
)


def rename(client, drawing, version, name):
    return client.patch(url(drawing, f"/versions/{version}/name"), json={"name": name})


def test_an_approved_plan_can_be_renamed_without_touching_it(client, drawing, db):
    v1 = approve(client, drawing, create(client, drawing))
    assert v1["name"] is None
    before = db.execute(ROW_SQL, (drawing[0], 1)).fetchone()[0]
    pdf = client.get(url(drawing, "/versions/1/pdf")).content

    r = rename(client, drawing, 1, "  Fewer setups ")
    assert r.status_code == 200, r.text
    assert r.json() == {**v1, "name": "Fewer setups"}  # revision and times too
    assert rename(client, drawing, 1, "First plan").json()["name"] == "First plan"
    assert client.get(url(drawing, "/versions/1")).json()["name"] == "First plan"

    assert db.execute(ROW_SQL, (drawing[0], 1)).fetchone()[0] == before
    assert client.get(url(drawing, "/versions/1/pdf")).content == pdf  # no name on the sheet
    with pytest.raises(
        psycopg.errors.IntegrityConstraintViolation, match="cannot be changed or deleted"
    ):
        db.execute("UPDATE process_plans SET revision = 99 WHERE drawing_id = %s", (drawing[0],))
    assert db.execute(ROW_SQL, (drawing[0], 1)).fetchone()[0] == before


def test_drafts_and_discarded_plans_can_be_named_and_a_name_removed(client, drawing, db):
    plan = create(client, drawing)
    assert rename(client, drawing, 1, "Try one").json()["revision"] == 1
    client.post(url(drawing, "/discard"), json={"version": 1, "expected_revision": 1})
    assert rename(client, drawing, 1, "Given up").json()["name"] == "Given up"
    for empty in ("   ", None):
        rename(client, drawing, 1, "x")
        r = rename(client, drawing, 1, empty)
        assert r.status_code == 200 and r.json()["name"] is None
        assert db.execute(NAME_ROWS, (drawing[0],)).fetchall() == []
    assert plan["name"] is None


def test_bad_names_and_versions_are_refused(client, drawing, db):
    create(client, drawing)
    assert rename(client, drawing, 1, "n" * 60).status_code == 200
    for bad in ("n" * 61, "two\nlines", 7):
        assert rename(client, drawing, 1, bad).status_code == 422
    assert client.patch(url(drawing, "/versions/1/name"), json={}).status_code == 422
    assert code(rename(client, drawing, 9, "x")) == (404, "PLAN_VERSION_NOT_FOUND")
    assert db.execute(NAME_ROWS, (drawing[0],)).fetchall() == [(1, "n" * 60)]


def test_a_draft_from_an_approved_plan_copies_its_name_once(client, drawing, db):
    v1 = approve(client, drawing, create(client, drawing))
    rename(client, drawing, 1, "First plan")
    v2 = edit(client, drawing, v1, {"op": "delete", "step": "F1.3"}).json()
    assert (v2["version"], v2["name"]) == (2, "First plan")
    rename(client, drawing, 2, "No countersink")
    rename(client, drawing, 1, "Original")
    assert db.execute(NAME_ROWS, (drawing[0],)).fetchall() == [
        (1, "Original"), (2, "No countersink")
    ]  # fmt: skip

    # no name on the source: none on the draft; a plan made from scratch has none either
    v2 = approve(client, drawing, client.get(url(drawing, "/versions/2")).json())
    rename(client, drawing, 2, None)
    v3 = edit(client, drawing, v2, {"op": "delete", "step": "F1.1"}).json()
    assert (v3["version"], v3["name"]) == (3, None)
    approve(client, drawing, v3)
    assert create(client, drawing)["name"] is None


def test_the_versions_list_gives_names_and_who(client, drawing):
    act_as("asha")
    v1 = approve(client, drawing, create(client, drawing))
    v2 = edit(client, drawing, v1, {"op": "delete", "step": "F1.3"}, by="ravi").json()
    act_as("meena")
    client.post(url(drawing, "/discard"),
                json={"version": 2, "expected_revision": v2["revision"]})  # fmt: skip
    rename(client, drawing, 1, "First plan")
    assert [
        (v["version"], v["name"], v["created_by"], v["approved_by"], v["discarded_by"])
        for v in client.get(url(drawing, "/versions")).json()
    ] == [(1, "First plan", "asha", "asha", None), (2, None, "ravi", None, "meena")]


# ── the table (migration 0008) ───────────────────────────────────────────────
def _row(db, drawing, version, **overrides):
    values = {
        "status": "draft", "based_on_version": None, "approved_at": None,
        "approval_json": None, "discarded_at": None,
    } | overrides  # fmt: skip
    pm = db.execute("SELECT id FROM part_models WHERE drawing_id = %s", (drawing[0],)).fetchone()[0]
    db.execute(
        "INSERT INTO process_plans (id, drawing_id, version, status, based_on_version, "
        "part_model_id, part_model_version, shop_code, planned_at, generated_json, plan_json, "
        "approved_at, approval_json, discarded_at, created_at, updated_at) VALUES "
        "(gen_random_uuid(), %s, %s, %s, %s, %s, 1, 'DEV-SHARED', now(), '{}', '{}', %s, %s, %s, "
        "now(), now())",
        (drawing[0], version, values["status"], values["based_on_version"], pm,
         values["approved_at"], values["approval_json"], values["discarded_at"]),
    )  # fmt: skip


@pytest.mark.parametrize(
    "version, overrides",
    [
        (0, {}),
        (1, {"status": "final"}),
        (1, {"status": "approved"}),  # no approved_at / approval_json
        (1, {"approved_at": "2026-12-22T10:00Z", "approval_json": "{}"}),  # a draft
        (1, {"status": "discarded"}),  # no discarded_at
        (1, {"based_on_version": 1}),
    ],
)
def test_the_table_refuses_inconsistent_rows(db, drawing, version, overrides):
    with pytest.raises(psycopg.errors.IntegrityError):
        _row(db, drawing, version, **overrides)


def test_one_draft_and_unique_versions_per_drawing(db, drawing):
    _row(db, drawing, 1)
    with pytest.raises(psycopg.errors.UniqueViolation, match="uq_process_plans_one_draft"):
        _row(db, drawing, 2)
    with pytest.raises(psycopg.errors.UniqueViolation, match="uq_process_plans_drawing_version"):
        _row(db, drawing, 1, status="discarded", discarded_at="2026-12-22T10:00Z")
    _row(db, drawing, 2, status="discarded", discarded_at="2026-12-22T10:00Z")
    _row(db, drawing, 3, status="approved", approved_at="2026-12-22T10:00Z", approval_json="{}")


def test_a_draft_can_be_changed_and_deleted(db, drawing):
    _row(db, drawing, 1)
    db.execute("UPDATE process_plans SET revision = 2 WHERE drawing_id = %s", (drawing[0],))
    db.execute("DELETE FROM process_plans WHERE drawing_id = %s", (drawing[0],))


def test_deleting_a_drawing_with_an_approved_plan_is_refused(db, drawing):
    """Item 3, as built now: the cascade reaches the trigger, so the whole delete fails."""
    _row(db, drawing, 1, status="approved", approved_at="2026-12-22T10:00Z", approval_json="{}")
    with pytest.raises(
        psycopg.errors.IntegrityConstraintViolation, match="cannot be changed or deleted"
    ):
        db.execute("DELETE FROM drawings WHERE id = %s", (drawing[0],))
    with pytest.raises(
        psycopg.errors.IntegrityConstraintViolation, match="cannot be changed or deleted"
    ):
        db.execute("DELETE FROM part_models WHERE drawing_id = %s", (drawing[0],))
    assert db.execute("SELECT count(*) FROM drawings WHERE id = %s", (drawing[0],)).fetchone()[0]


def test_models_match_the_migration(tooling_db):
    engine = create_engine(tooling_db.dsn.replace("postgresql://", "postgresql+psycopg2://", 1))
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"include_object": include_object})
            diffs = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()
    assert [d for d in diffs if "process_plan" in repr(d)] == []


def test_migration_0008_downgrades_and_upgrades(tooling_db):
    """On a fresh database of its own: head -> 0007 (table, trigger and function gone)
    -> head."""
    from pathlib import Path
    from unittest.mock import patch

    from app.core.config import settings

    backend = Path(__file__).resolve().parents[2]
    admin_dsn = tooling_db.dsn.rsplit("/", 1)[0] + "/postgres"
    name = f"c2p_test_m4d_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
        try:
            with (patch.object(settings, "POSTGRES_DB", name),
                  patch.object(settings, "POSTGRES_PORT", tooling_db.port),
                  patch("logging.config.fileConfig")):  # fmt: skip
                config = Config(str(backend / "alembic.ini"))
                config.set_main_option("script_location", str(backend / "alembic"))
                command.upgrade(config, "head")
                with psycopg.connect(tooling_db.dsn.rsplit("/", 1)[0] + f"/{name}") as conn:
                    assert _plan_objects(conn) == (1, 1)
                command.downgrade(config, "0007")
                with psycopg.connect(tooling_db.dsn.rsplit("/", 1)[0] + f"/{name}") as conn:
                    assert _plan_objects(conn) == (0, 0)
                command.upgrade(config, "head")
                with psycopg.connect(tooling_db.dsn.rsplit("/", 1)[0] + f"/{name}") as conn:
                    assert _plan_objects(conn) == (1, 1)
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _plan_objects(conn) -> tuple[int, int]:
    tables = conn.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = 'process_plans'"
    ).fetchone()[0]
    functions = conn.execute(
        "SELECT count(*) FROM pg_proc WHERE proname = 'process_plans_final_is_final'"
    ).fetchone()[0]
    return tables, functions


def test_saved_json_is_the_generated_result_and_the_document(client, drawing, db):
    create(client, drawing)
    gen, doc = db.execute(
        "SELECT generated_json, plan_json FROM process_plans WHERE drawing_id = %s", (drawing[0],)
    ).fetchone()
    assert gen["part_model_version"] == 1 and len(gen["features"]) == 1
    assert [s["step_key"] for s in doc["steps"]] == ["F1.1", "F1.2", "F1.3", "F1.4"]
    assert json.loads(json.dumps(doc))["shop_code"] == "DEV-SHARED"


_ = (PART, STOCK)  # the drawing's part model is test_process_plan_db's PART + STOCK
