"""
Two real accounts against the whole app, on the temporary database: B can neither read nor
change anything of A's. Every route the app serves has to be listed here or sit under a
drawing, so a new endpoint fails this test until someone says who may use it.
Skipped when Postgres cannot be reached (see tests/conftest.py).
"""

import asyncio
import uuid

import psycopg
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.testclient import TestClient

from app.api.v1 import drawings as drawings_api
from app.core.config import settings
from app.main import app
from app.services import drawing_repository
from app.services.auth.service import get_auth_sessions
from app.services.part_model.repository import get_part_model_sessions
from app.services.process_plan.repository import get_process_plan_sessions
from app.services.shop.common import get_tooling_sessions
from app.services.storage import get_file_storage
from app.services.verification import repository as verification_repository
from tests.fakes import FakeStorage
from tests.integration.test_lock_db import DOCS, routes_of

pytestmark = pytest.mark.real_auth

SITE = "http://localhost:3000"
API = "/api/v1"

# every route that is not under /drawings/{drawing_id}, by what protects it
NOT_PERSONAL = {  # open, your own session, or the same for everyone
    ("POST", "/auth/signup"), ("POST", "/auth/login"), ("POST", "/auth/logout"),
    ("GET", "/auth/me"), ("GET", "/health"), ("GET", "/upload-config"), ("GET", "/stock"),
    ("GET", "/part-model/vocabulary"), ("GET", "/catalog/tool-categories"),
    ("GET", "/catalog/tools/{tool_code:path}"), ("GET", "/catalog/machine-types"),
    ("GET", "/catalog/starter-kits"), ("GET", "/catalog/starter-kits/{kit_code}"),
}
YOUR_OWN = {("GET", "/drawings"), ("POST", "/drawings"), ("GET", "/verifications")}
SHARED_UNTIL_PHASE_3 = {  # the shop is not separated yet
    ("GET", "/shops"), ("GET", "/shops/default"), ("GET", "/catalog/tools"),
    ("GET", "/catalog/machines"),
}


def under_shop(path):
    return path.startswith(API + "/shops/{shop_code}")


def under_drawing(path):
    return "{drawing_id}" in path


def drawing_routes():
    return sorted((m, p) for m, p in routes_of(app) if under_drawing(p))


def fill(path, drawing_id):
    values = {"drawing_id": str(drawing_id), "version": "1", "step_key": "F1.1"}
    for name, value in values.items():
        path = path.replace("{" + name + "}", value)
    return path


@pytest.fixture
def world(tooling_db, monkeypatch):
    """Asha and Ben, each logged in; Asha has one drawing, and one drawing has no owner."""
    engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    for dependency in (get_auth_sessions, get_part_model_sessions, get_process_plan_sessions,
                       get_tooling_sessions):
        app.dependency_overrides[dependency] = lambda: maker
    storage = FakeStorage()
    app.dependency_overrides[get_file_storage] = lambda: storage
    monkeypatch.setattr(drawing_repository, "AsyncSessionLocal", maker)
    monkeypatch.setattr(verification_repository, "AsyncSessionLocal", maker)
    monkeypatch.setattr(settings, "CORS_ORIGINS", [SITE])

    async def no_extraction(drawing_id):
        return None

    monkeypatch.setattr(drawings_api, "run_extraction", no_extraction)

    def account(name):
        client = TestClient(app, raise_server_exceptions=False, headers={"Origin": SITE})
        email = f"{name}-{uuid.uuid4().hex[:10]}@example.com"
        body = {"name": name, "email": email, "password": "correct horse battery"}
        r = client.post(API + "/auth/signup", json=body)
        assert r.status_code == 201, r.text
        return client

    asha, ben = account("asha"), account("ben")
    theirs = asha.post(API + "/drawings", files={"file": ("asha.png", b"x", "image/png")})
    assert theirs.status_code == 202, theirs.text
    drawing = theirs.json()["drawing_id"]
    ownerless = str(uuid.uuid4())
    with psycopg.connect(tooling_db.dsn) as db:
        db.execute(
            "INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at)"
            " VALUES (%s, 'old.png', 'png', 'x', 'extracted', now())", (ownerless,))
        db.execute("UPDATE drawings SET status = 'extracted' WHERE id = %s", (drawing,))
        for owned in (drawing, ownerless):
            db.execute(
                "INSERT INTO extractions (id, drawing_id, raw_json, checks_json, extracted_at)"
                " VALUES (gen_random_uuid(), %s, '{}', '{}', now())", (owned,))
    yield {"asha": asha, "ben": ben, "drawing": drawing, "ownerless": ownerless,
           "dsn": tooling_db.dsn}
    with psycopg.connect(tooling_db.dsn) as db:
        db.execute("DELETE FROM drawings WHERE id IN (%s, %s)", (drawing, ownerless))
    app.dependency_overrides.clear()
    asyncio.run(engine.dispose())


def rows_of(world, drawing_id):
    with psycopg.connect(world["dsn"]) as db:
        return [
            db.execute(f"SELECT t::text FROM {table} t WHERE {column} = %s ORDER BY 1",
                       (drawing_id,)).fetchall()
            for table, column in (("drawings", "id"), ("extractions", "drawing_id"),
                                  ("verifications", "drawing_id"), ("part_models", "drawing_id"),
                                  ("process_plans", "drawing_id"))
        ]


def test_every_route_says_who_may_use_it():
    listed = {(m, API + p) for m, p in NOT_PERSONAL | YOUR_OWN | SHARED_UNTIL_PHASE_3}
    unlisted = {
        (m, p) for m, p in routes_of(app)
        if p not in DOCS and (m, p) not in listed and not under_drawing(p) and not under_shop(p)
    }
    assert unlisted == set()
    assert len(drawing_routes()) >= 25  # the walk below really found them


@pytest.mark.parametrize("which", ["drawing", "ownerless"])
def test_someone_elses_drawing_looks_like_no_drawing_at_all(world, which):
    """Asha's drawing, and one nobody owns, against every route under a drawing."""
    ben, target, nothing = world["ben"], world[which], str(uuid.uuid4())
    before = rows_of(world, target)
    for method, path in drawing_routes():
        real = ben.request(method, fill(path, target), json={})
        missing = ben.request(method, fill(path, nothing), json={})
        assert real.status_code == 404, (method, path, real.status_code, real.text)
        assert real.json()["error"]["code"] == "DRAWING_NOT_FOUND", (method, path)
        assert real.text.replace(target, nothing) == missing.text, (method, path)
    assert rows_of(world, target) == before


def test_the_owner_still_gets_in(world):
    asha, drawing = world["asha"], world["drawing"]
    for method, path in drawing_routes():
        if method != "GET":  # writing routes may call a model
            continue
        r = asha.get(fill(path, drawing))
        assert r.status_code < 500, (path, r.text)
        assert r.status_code != 404 or r.json()["error"]["code"] != "DRAWING_NOT_FOUND", path
    assert asha.get(f"{API}/drawings/{drawing}").status_code == 200
    assert asha.get(f"{API}/drawings/{drawing}/verification").status_code == 200


def test_the_lists_hold_only_your_own(world):
    asha, ben, drawing = world["asha"], world["ben"], world["drawing"]
    assert asha.get(f"{API}/drawings/{drawing}/verification").status_code == 200  # makes a row
    assert [d["drawing_id"] for d in asha.get(API + "/drawings").json()] == [drawing]
    assert [v["drawing_id"] for v in asha.get(API + "/verifications").json()] == [drawing]
    assert ben.get(API + "/drawings").json() == []
    assert ben.get(API + "/verifications").json() == []
