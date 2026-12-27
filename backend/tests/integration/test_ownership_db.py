"""
Two real accounts against the whole app, on the temporary database: B can neither read nor
change anything of A's. Every route the app serves has to be listed here or sit under a
drawing or a shop, so a new endpoint fails this test until someone says who may use it.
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
from app.services import drawing_repository, project_repository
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

# every route that is not under a drawing, a shop or a project, by what protects it
NOT_PERSONAL = {  # open, your own session, or the same for everyone
    ("POST", "/auth/signup"), ("POST", "/auth/login"), ("POST", "/auth/logout"),
    ("GET", "/auth/me"), ("PATCH", "/auth/me"), ("GET", "/health"), ("GET", "/upload-config"), ("GET", "/stock"),
    ("GET", "/part-model/vocabulary"), ("GET", "/catalog/tool-categories"),
    ("GET", "/catalog/tools/{tool_code:path}"), ("GET", "/catalog/machine-types"),
    ("GET", "/catalog/starter-kits"), ("GET", "/catalog/starter-kits/{kit_code}"),
}
YOUR_OWN = {  # answers from your own drawings and shop only; each has a test below
    ("GET", "/drawings"), ("POST", "/drawings"), ("GET", "/verifications"), ("GET", "/shops"),
    ("GET", "/shops/default"), ("GET", "/catalog/tools"), ("GET", "/catalog/machines"),
    ("GET", "/projects"), ("POST", "/projects"),
}


def under_shop(path):
    return path.startswith(API + "/shops/{shop_code}")


def under_drawing(path):
    return "{drawing_id}" in path


def under_project(path):
    return path.startswith(API + "/projects/{project_id}")


def project_routes():
    return sorted((m, p) for m, p in routes_of(app) if under_project(p))


def drawing_routes():
    return sorted((m, p) for m, p in routes_of(app) if under_drawing(p))


def shop_routes():
    return sorted((m, p) for m, p in routes_of(app) if under_shop(p))


def fill(path, drawing_id="", shop_code="", project_id=""):
    values = {"drawing_id": str(drawing_id), "version": "1", "step_key": "F1.1", "page": "1",
              "shop_code": shop_code, "project_id": str(project_id), "tool_code:path": "ANY-TOOL", "machine_code": "ANY"}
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
    monkeypatch.setattr(project_repository, "AsyncSessionLocal", maker)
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
    first = asha.post(API + "/projects", json={"name": "First"}).json()["project_id"]
    theirs = asha.post(API + "/drawings", data={"project_id": first},
                       files={"file": ("asha.png", b"x", "image/png")})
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
    listed = {(m, API + p) for m, p in NOT_PERSONAL | YOUR_OWN}
    unlisted = {
        (m, p) for m, p in routes_of(app)
        if p not in DOCS and (m, p) not in listed and not under_drawing(p) and not under_shop(p)
        and not under_project(p)
    }
    assert unlisted == set()
    assert len(drawing_routes()) >= 25  # the walks below really found them
    assert len(shop_routes()) >= 14
    assert len(project_routes()) >= 3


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


# ── projects ─────────────────────────────────────────────────────────────────
def new_project(client, name, **more):
    r = client.post(API + "/projects", json={"name": name, **more})
    assert r.status_code == 201, r.text
    return r.json()["project_id"]


def upload(client, name, project_id):
    r = client.post(API + "/drawings", data={"project_id": project_id},
                    files={"file": (name, b"x", "image/png")})
    assert r.status_code == 202, r.text
    return r.json()["drawing_id"]


def test_each_project_holds_only_its_own_drawings(world):
    asha = world["asha"]
    pump, gear = new_project(asha, "  Pump  "), new_project(asha, "Gear", description="  ")
    in_pump, in_gear = upload(asha, "p.png", pump), upload(asha, "g.png", gear)
    for project, drawing in ((pump, in_pump), (gear, in_gear)):
        rows = asha.get(f"{API}/projects/{project}/drawings").json()
        assert [(d["drawing_id"], d["stage"], d["next_step"]) for d in rows] == [
            (drawing, "reading", "wait")
        ]
        listed = asha.get(API + "/drawings", params={"project_id": project}).json()
        assert [(d["drawing_id"], d["project_id"]) for d in listed] == [(drawing, project)]
    found = {p["project_id"]: p for p in asha.get(API + "/projects").json()}
    assert (found[pump]["name"], found[pump]["drawing_count"]) == ("Pump", 1)
    assert found[gear]["description"] is None
    assert sorted(p["name"] for p in found.values()) == ["First", "Gear", "Pump"]

    with psycopg.connect(world["dsn"]) as db:
        db.execute("UPDATE drawings SET status = 'extracted' WHERE id = %s", (in_pump,))
        db.execute("INSERT INTO extractions (id, drawing_id, raw_json, checks_json, extracted_at)"
                   " VALUES (gen_random_uuid(), %s, '{}', '{}', now())", (in_pump,))
    assert asha.get(f"{API}/drawings/{in_pump}/verification").status_code == 200
    for project, expected in ((pump, [in_pump]), (gear, [])):
        rows = asha.get(API + "/verifications", params={"project_id": project}).json()
        assert [v["drawing_id"] for v in rows] == expected


def test_a_project_can_be_renamed_and_starts_empty(world):
    asha = world["asha"]
    project = new_project(asha, "Pump", description="Spares")
    made = asha.get(f"{API}/projects/{project}").json()
    assert (made["drawing_count"], made["description"]) == (0, "Spares")
    assert asha.get(f"{API}/projects/{project}/drawings").json() == []
    renamed = asha.patch(f"{API}/projects/{project}", json={"name": " Pump 2 "})
    assert renamed.status_code == 200, renamed.text
    assert (renamed.json()["name"], renamed.json()["description"]) == ("Pump 2", "Spares")
    assert renamed.json()["updated_at"] > made["updated_at"]
    for bad in ("", "   ", "x" * 101, "a\nb"):
        assert asha.post(API + "/projects", json={"name": bad}).status_code == 422, repr(bad)
        assert asha.patch(f"{API}/projects/{project}", json={"name": bad}).status_code == 422
    assert asha.delete(f"{API}/projects/{project}").status_code == 405


def test_someone_elses_project_looks_like_no_project_at_all(world):
    asha, ben, nothing = world["asha"], world["ben"], str(uuid.uuid4())
    theirs = new_project(asha, "Pump")
    for method, path in project_routes():
        body = {"name": "Mine now"}
        real = ben.request(method, fill(path, project_id=theirs), json=body)
        missing = ben.request(method, fill(path, project_id=nothing), json=body)
        assert real.status_code == 404, (method, path, real.status_code, real.text)
        assert real.json()["error"]["code"] == "PROJECT_NOT_FOUND", (method, path)
        assert real.text.replace(theirs, nothing) == missing.text, (method, path)
    # and by query or form field
    refused = [
        ben.get(API + "/drawings", params={"project_id": theirs}),
        ben.get(API + "/verifications", params={"project_id": theirs}),
        ben.post(API + "/drawings", data={"project_id": theirs},
                 files={"file": ("b.png", b"x", "image/png")}),
    ]
    for r in refused:
        assert (r.status_code, r.json()["error"]["code"]) == (404, "PROJECT_NOT_FOUND"), r.text
    assert asha.get(f"{API}/projects/{theirs}").json()["name"] == "Pump"
    assert asha.get(f"{API}/projects/{theirs}/drawings").json() == []
    assert ben.get(API + "/projects").json() == []
    assert ben.get(API + "/drawings").json() == []


# ── shops ────────────────────────────────────────────────────────────────────
def shop_of(client):
    r = client.get(API + "/shops/default")
    assert r.status_code == 200, r.text
    return r.json()["shop_code"]


def one(world, sql, *args):
    with psycopg.connect(world["dsn"]) as db:
        return db.execute(sql, args).fetchone()[0]


def shop_rows(world, code):
    with psycopg.connect(world["dsn"]) as db:
        return [
            db.execute(f"SELECT t::text FROM {table} t WHERE shop_code = %s ORDER BY 1",
                       (code,)).fetchall()
            for table in ("shops", "shop_tool_inventory", "shop_machines", "inventory_events")
        ]


def test_a_new_account_has_one_empty_shop_of_its_own(world):
    asha, ben = world["asha"], world["ben"]
    codes = {shop_of(asha), shop_of(ben)}
    assert len(codes) == 2 and "DEV-SHARED" not in codes
    for client in (asha, ben):
        code = shop_of(client)
        assert [s["shop_code"] for s in client.get(API + "/shops").json()] == [code]
        assert client.get(f"{API}/shops/{code}/machines").json() == []
        assert client.get(f"{API}/shops/{code}/tools").json()["total"] == 0
    assert asha.get(API + "/drawings").status_code == 200
    assert ben.get(API + "/drawings").json() == []


def test_someone_elses_shop_looks_like_no_shop_at_all(world):
    """Asha's shop, with something in it, and the shared and sample shops, against Ben."""
    asha, ben = world["asha"], world["ben"]
    theirs = shop_of(asha)
    kit = asha.get(API + "/catalog/starter-kits").json()[0]["kit_code"]
    applied = asha.post(f"{API}/shops/{theirs}/apply-kit", json={"kit_code": kit})
    assert applied.status_code == 200, applied.text
    for target in (theirs, "DEV-SHARED", "DEMO-BLR-01"):
        before = shop_rows(world, target)
        for method, path in shop_routes():
            real = ben.request(method, fill(path, shop_code=target), json={})
            missing = ben.request(method, fill(path, shop_code="NO-SUCH"), json={})
            assert real.status_code == 404, (method, path, real.status_code, real.text)
            assert real.json()["error"]["code"] == "SHOP_NOT_FOUND", (method, path)
            assert real.text.replace(target, "NO-SUCH") == missing.text, (method, path)
        assert shop_rows(world, target) == before


def test_a_shop_code_in_a_query_or_a_body_is_checked_too(world):
    asha, ben = world["asha"], world["ben"]
    theirs = shop_of(asha)
    bens = new_project(ben, "Bens")
    mine = ben.post(API + "/drawings", data={"project_id": bens},
                    files={"file": ("ben.png", b"x", "image/png")}).json()
    for target in (theirs, "DEV-SHARED"):
        listed = ben.get(API + "/catalog/tools", params={"shop_code": target})
        planned = ben.post(f"{API}/drawings/{mine['drawing_id']}/process-plan",
                           json={"shop_code": target})
        for r in (listed, planned):
            assert (r.status_code, r.json()["error"]["code"]) == (404, "SHOP_NOT_FOUND"), r.text
    assert ben.get(API + "/catalog/tools").status_code == 200
    with psycopg.connect(world["dsn"]) as db:
        db.execute("DELETE FROM drawings WHERE id = %s", (mine["drawing_id"],))


def test_the_catalogue_counts_only_your_own_tools(world):
    asha, ben = world["asha"], world["ben"]
    code = one(world, "SELECT tool_code FROM tools WHERE origin = 'generic_standard'"
                      " AND is_active AND position('/' in tool_code) = 0 ORDER BY 1 LIMIT 1")
    put = asha.put(f"{API}/shops/{shop_of(asha)}/tools/{code}", json={"qty_owned": 7})
    assert put.status_code == 200, put.text

    def owned(client):
        items = client.get(API + "/catalog/tools", params={"q": code}).json()["items"]
        return next(i["owned_qty"] for i in items if i["tool_code"] == code)

    assert (owned(asha), owned(ben)) == (7, 0)


def test_a_machine_you_enter_yourself_is_only_yours(world):
    asha, ben = world["asha"], world["ben"]
    kind = one(world, "SELECT machine_type FROM machine_types ORDER BY 1 LIMIT 1")
    added = asha.post(f"{API}/shops/{shop_of(asha)}/machines/custom",
                      json={"machine_type": kind, "model": "Ashas own", "qty_owned": 1})
    assert added.status_code == 201, added.text
    machine = added.json()["machine_code"]

    def catalogue(client):
        return {m["machine_code"] for m in client.get(API + "/catalog/machines").json()}

    try:
        assert machine in catalogue(asha) and machine not in catalogue(ben)
        assert catalogue(ben)  # the shared machines are still there
        taken = ben.put(f"{API}/shops/{shop_of(ben)}/machines/{machine}", json={"qty_owned": 1})
        unknown = ben.put(f"{API}/shops/{shop_of(ben)}/machines/USR-NOPE", json={"qty_owned": 1})
        assert (taken.status_code, unknown.status_code) == (404, 404)
        assert taken.text.replace(machine, "USR-NOPE") == unknown.text
    finally:
        with psycopg.connect(world["dsn"]) as db:
            db.execute("DELETE FROM shop_machines WHERE machine_code = %s", (machine,))
            db.execute("DELETE FROM machines WHERE machine_code = %s", (machine,))
