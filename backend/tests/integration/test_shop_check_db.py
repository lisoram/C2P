"""
The shop check (migration 0015, /drawings/{id}/shop-check) on the migrated + seeded test
database: one check per part model version, only for the newest confirmed one and a shop with a
tool and a machine; idempotent, one row under two requests at once; planning does not ask for it;
the migration marks part models that already have a plan as checked.
Another user's drawing gives 404: test_ownership_db covers every route under a drawing.
Skipped when Postgres cannot be reached (see tests/conftest.py).
"""

import asyncio
import uuid
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest
from alembic.config import Config
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.testclient import TestClient

from alembic import command
from tests.integration.test_process_plan_db import _insert
from tests.logins import act_as


@pytest.fixture
def client(tooling_db):
    from app.core import db as core_db
    from app.main import app
    from app.services.part_model.repository import get_part_model_sessions
    from app.services.process_plan.repository import get_process_plan_sessions
    from app.services.shop.common import get_tooling_sessions

    engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    deps = (get_part_model_sessions, get_process_plan_sessions, get_tooling_sessions)
    for dep in deps:
        app.dependency_overrides[dep] = lambda: sessions
    try:
        with TestClient(app) as c:
            c.sessions = sessions
            yield c
            c.portal.call(core_db.engine.dispose)
    finally:
        for dep in deps:
            app.dependency_overrides.pop(dep, None)
        asyncio.run(engine.dispose())


@pytest.fixture
def stocked(db):
    """The user's shop for these tests: one tool type and one machine."""
    from app.api.v1.ownership import get_user_shops
    from app.main import app

    code = f"TEST-{uuid.uuid4().hex[:8].upper()}"
    db.execute("INSERT INTO shops (shop_code, name, is_sample, is_default) VALUES (%s, 'check', true, false)", (code,))
    db.execute("INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available, created_at, "
               "updated_at) SELECT %s, tool_code, 1, 1, now(), now() FROM tools LIMIT 1", (code,))  # fmt: skip
    db.execute("INSERT INTO shop_machines (shop_code, machine_code, qty_owned, qty_available, created_at, "
               "updated_at) SELECT %s, machine_code, 1, 1, now(), now() FROM machines "
               "WHERE origin <> 'user_entered' LIMIT 1", (code,))  # fmt: skip

    class Mine:
        async def mine(self):
            return code

    app.dependency_overrides[get_user_shops] = Mine
    yield code
    db.execute("DELETE FROM shops WHERE shop_code = %s", (code,))


@pytest.fixture
def drawing(db, stocked):
    """A drawing with a confirmed verification and no part model yet."""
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
    yield drawing_id, verification_id
    with db.transaction():
        db.execute("ALTER TABLE process_plans DISABLE TRIGGER process_plans_final_is_final")
        db.execute("DELETE FROM drawings WHERE id = %s", (drawing_id,))
        db.execute("ALTER TABLE process_plans ENABLE TRIGGER process_plans_final_is_final")


def url(drawing):
    return f"/api/v1/drawings/{drawing[0]}/shop-check"


def code(r):
    return r.status_code, r.json()["error"]["code"]


def test_no_part_model_is_not_checked_and_not_an_error(client, drawing):
    r = client.get(url(drawing))
    assert r.status_code == 200
    assert r.json() == {"checked": False, "part_model_version": None, "checked_at": None, "checked_by": None}
    assert code(client.post(url(drawing), json={"part_model_version": 1})) == (404, "PART_MODEL_NOT_FOUND")


def test_a_draft_part_model_cannot_be_checked(client, db, drawing):
    _insert(db, drawing, 1, confirmed=False)
    assert code(client.post(url(drawing), json={"part_model_version": 1})) == (409, "PART_MODEL_NOT_CONFIRMED")
    assert client.get(url(drawing)).json()["checked"] is False


def test_check_the_newest_confirmed_version_once(client, db, drawing):
    _insert(db, drawing, 1, confirmed=True)
    assert client.get(url(drawing)).json() == {
        "checked": False, "part_model_version": 1, "checked_at": None, "checked_by": None
    }  # fmt: skip
    act_as("asha")
    first = client.post(url(drawing), json={"part_model_version": 1})
    assert first.status_code == 200, first.text
    body = first.json()
    assert (body["checked"], body["part_model_version"], body["checked_by"]) == (True, 1, "asha")
    assert body["checked_at"].endswith("+05:30")
    act_as("ravi")  # pressed twice (or by someone else): the first check, unchanged
    assert client.post(url(drawing), json={"part_model_version": 1}).json() == body
    assert client.get(url(drawing)).json() == body
    assert db.execute("SELECT count(*) FROM shop_checks sc JOIN part_models p ON p.id = sc.part_model_id "
                      "WHERE p.drawing_id = %s", (drawing[0],)).fetchone()[0] == 1  # fmt: skip


def test_only_the_newest_version_counts(client, db, drawing):
    _insert(db, drawing, 1, confirmed=True)
    assert client.post(url(drawing), json={"part_model_version": 1}).status_code == 200
    assert code(client.post(url(drawing), json={"part_model_version": 2})) == (409, "PART_MODEL_NOT_LATEST")
    _insert(db, drawing, 2, confirmed=False)  # a new version needs a new check
    assert client.get(url(drawing)).json() == {
        "checked": False, "part_model_version": 2, "checked_at": None, "checked_by": None
    }  # fmt: skip
    r = client.post(url(drawing), json={"part_model_version": 1})  # made in another tab meanwhile
    assert code(r) == (409, "PART_MODEL_NOT_LATEST")
    assert r.json()["error"]["details"]["latest_version"] == 2
    assert code(client.post(url(drawing), json={"part_model_version": 2})) == (409, "PART_MODEL_NOT_CONFIRMED")


def test_an_empty_shop_cannot_be_checked(client, db, drawing, shop):
    from app.api.v1.ownership import get_user_shops
    from app.main import app

    class Empty:
        async def mine(self):
            return shop  # the fresh empty shop of the fixture

    _insert(db, drawing, 1, confirmed=True)
    app.dependency_overrides[get_user_shops] = Empty
    r = client.post(url(drawing), json={"part_model_version": 1})
    assert code(r) == (409, "SHOP_EMPTY")
    assert r.json()["error"]["details"]["tool_types_owned"] == 0
    assert client.get(url(drawing)).json()["checked"] is False


def test_two_checks_at_once_make_one_row(client, db, drawing, stocked):
    from app.services.shop.inventory import InventoryService
    from app.services.shop_check import ShopCheckService

    _insert(db, drawing, 1, confirmed=True)
    service = ShopCheckService(client.sessions)

    async def both():
        return await asyncio.gather(
            *(service.check(drawing[0], 1, name, stocked, InventoryService(client.sessions))
              for name in ("asha", "ravi"))
        )  # fmt: skip

    a, b = client.portal.call(both)
    assert a == b and a.checked
    assert db.execute("SELECT count(*) FROM shop_checks sc JOIN part_models p ON p.id = sc.part_model_id "
                      "WHERE p.drawing_id = %s", (drawing[0],)).fetchone()[0] == 1  # fmt: skip


def test_planning_does_not_ask_for_a_check_and_a_confirmed_part_model_stays_final(client, db, drawing):
    _insert(db, drawing, 1, confirmed=True)
    r = client.post(f"/api/v1/drawings/{drawing[0]}/process-plan")
    assert r.status_code == 201, r.text  # a screen rule only
    assert client.post(url(drawing), json={"part_model_version": 1}).status_code == 200
    with pytest.raises(psycopg.Error):
        db.execute("UPDATE part_models SET generated_by = 'x' WHERE drawing_id = %s", (drawing[0],))


def test_migration_0015_marks_planned_part_models_as_checked_and_downgrades(client, db, tooling_db, drawing):
    """On the test database: head -> 0014 (table gone) -> head, with a plan made before."""
    _insert(db, drawing, 1, confirmed=True)
    act_as("asha")
    plan = client.post(f"/api/v1/drawings/{drawing[0]}/process-plan").json()
    # a second part model planned by nobody known
    other = (uuid.uuid4(), drawing[1])
    db.execute("INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at) "
               "SELECT %s, file_name, file_type, mongo_file_id, status, created_at FROM drawings WHERE id = %s",
               (other[0], drawing[0]))  # fmt: skip
    _insert(db, other, 1, confirmed=True)
    db.execute(
        "INSERT INTO process_plans (id, drawing_id, version, status, part_model_id, part_model_version, "
        "shop_code, planned_at, generated_json, plan_json, created_by, created_at, updated_at) "
        "SELECT gen_random_uuid(), %s, 1, 'draft', p.id, 1, 'DEV-SHARED', now(), '{}', '{}', '  ', "
        "now(), now() FROM part_models p WHERE p.drawing_id = %s",
        (other[0], other[0]),
    )
    from app.core.config import settings

    backend = Path(__file__).resolve().parents[2]
    with (patch.object(settings, "POSTGRES_DB", tooling_db.dsn.rsplit("/", 1)[1]),
          patch.object(settings, "POSTGRES_PORT", tooling_db.port),
          patch("logging.config.fileConfig")):  # fmt: skip
        config = Config(str(backend / "alembic.ini"))
        config.set_main_option("script_location", str(backend / "alembic"))
        try:
            command.downgrade(config, "0014")
            assert db.execute("SELECT to_regclass('shop_checks')").fetchone()[0] is None
        finally:
            command.upgrade(config, "head")
    rows = db.execute(
        "SELECT p.drawing_id, sc.checked_by, sc.checked_at = pl.created_at FROM shop_checks sc "
        "JOIN part_models p ON p.id = sc.part_model_id JOIN process_plans pl ON pl.part_model_id = p.id "
        "WHERE p.drawing_id IN (%s, %s) ORDER BY sc.checked_by",
        (drawing[0], other[0]),
    ).fetchall()
    assert rows == [(drawing[0], "asha", True), (other[0], "earlier plan", True)]
    assert plan["created_by"] == "asha"
    assert client.get(url(drawing)).json()["checked_by"] == "asha"
    db.execute("DELETE FROM drawings WHERE id = %s", (other[0],))
