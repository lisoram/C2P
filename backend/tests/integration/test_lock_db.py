"""The lock (phase C): every route needs a login, and changes must come from our site."""

import asyncio
import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.auth import service

pytestmark = pytest.mark.real_auth

SITE = "http://localhost:3000"
OPEN = {("POST", "/api/v1/auth/signup"), ("POST", "/api/v1/auth/login")}
DOCS = {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}  # development only
BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(tooling_db, monkeypatch):
    """The app as it is, its logins in the temporary database. No lifespan."""
    engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    app.dependency_overrides[service.get_auth_sessions] = lambda: maker
    monkeypatch.setattr(settings, "CORS_ORIGINS", [SITE])
    yield TestClient(app, raise_server_exceptions=False, headers={"Origin": SITE})
    app.dependency_overrides.pop(service.get_auth_sessions, None)
    asyncio.run(engine.dispose())


def routes_of(application):
    """(method, path) of everything the app serves. Anything this can't read (a mounted
    app, a websocket) fails the test rather than being skipped."""
    for route in application.routes:
        if hasattr(route, "effective_route_contexts"):  # an included router
            found = list(route.effective_route_contexts())
        else:
            found = [route]
        for item in found:
            methods = getattr(item, "methods", None)
            assert methods, f"cannot tell whether this route is locked: {item!r}"
            for method in sorted(methods - {"HEAD"}):
                yield method, item.path


def open_routes(application, client):
    """Routes that answer a logged-out visitor with anything but 401."""
    found = set()
    for method, path in routes_of(application):
        if (method, path) in OPEN or path in DOCS:
            continue
        url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
        if client.request(method, url).status_code != 401:
            found.add((method, path))
    return found


def signed_up(client) -> str:
    email = f"lock-{uuid.uuid4().hex[:10]}@example.com"
    body = {"name": "Meera", "email": email, "password": "correct horse battery"}
    assert client.post("/api/v1/auth/signup", json=body).status_code == 201
    return email


def test_every_route_needs_a_login(client):
    routes = set(routes_of(app))
    assert len(routes) > 50 and OPEN <= routes
    assert open_routes(app, client) == set()


def test_the_walk_notices_an_open_endpoint(client):
    changed = FastAPI(exception_handlers=app.exception_handlers)
    changed.router.routes = list(app.router.routes)
    extra = APIRouter()

    @extra.get("/api/v1/forgotten")
    def forgotten():
        return {}

    changed.include_router(extra)
    assert ("GET", "/api/v1/forgotten") in open_routes(changed, TestClient(changed))


def test_an_endpoint_added_to_the_api_router_is_locked_by_itself(client):
    from app.api.v1.guard import guard
    from app.api.v1.ownership import own_resources
    from app.api.v1.router import router

    assert [d.dependency for d in router.dependencies] == [guard, own_resources]
    assert all(isinstance(r, APIRoute) or hasattr(r, "original_router") for r in router.routes)


def test_docs_pages_exist_only_on_a_developers_machine():
    script = ("from app.main import app; "
              "print([p for p in (app.docs_url, app.redoc_url, app.openapi_url) if p])")
    env = {**__import__("os").environ, "APP_ENV": "production"}
    out = subprocess.run([sys.executable, "-c", script], cwd=BACKEND, env=env, check=True,
                         capture_output=True, text=True).stdout
    assert out.strip().splitlines()[-1] == "[]"


def test_a_logged_in_user_gets_through_and_logging_out_locks_again(client):
    signed_up(client)
    assert client.get("/api/v1/upload-config").status_code == 200
    token = client.cookies["c2p_session"]
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.set("c2p_session", token)
    assert client.get("/api/v1/upload-config").status_code == 401


def test_an_expired_session_is_locked_out(client, db):
    email = signed_up(client)
    db.execute("UPDATE sessions SET expires_at = now() - interval '1 second' WHERE user_id = "
               "(SELECT id FROM users WHERE email = %s)", (email,))
    assert client.get("/api/v1/upload-config").status_code == 401


@pytest.mark.parametrize("origin", ["http://evil.example", "http://localhost:3001", "null", None])
def test_a_change_from_another_origin_is_refused(client, origin):
    signed_up(client)
    headers = {} if origin is None else {"Origin": origin}
    client.headers.pop("Origin")
    for url in ("/api/v1/auth/logout", "/api/v1/auth/login", "/api/v1/drawings"):
        response = client.post(url, headers=headers, json={})
        assert response.status_code == 403, url
        assert response.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200  # reading is fine


def test_the_pdf_link_works_with_the_cookie_alone(client, monkeypatch):
    """A plain link sends no Origin header: it must get past the lock (404: no such plan)."""
    from app.api.v1.ownership import own_resources
    from app.api.v1.process_plan import get_process_plan_service

    # whose drawing it is, is test_ownership_db's subject; this one is about the cookie
    app.dependency_overrides[own_resources] = lambda: None
    signed_up(client)
    client.headers.pop("Origin")
    url = f"/api/v1/drawings/{uuid.uuid4()}/process-plan/versions/1/pdf"

    class NoPlan:
        async def sheet(self, *args):
            from app.core.errors import AppError

            raise AppError(404, "PROCESS_PLAN_NOT_FOUND", "no plan")

        def __getattr__(self, name):
            return self.sheet

    app.dependency_overrides[get_process_plan_service] = NoPlan
    try:
        assert client.get(url).status_code == 404
        client.cookies.clear()
        assert client.get(url).status_code == 401
    finally:
        app.dependency_overrides.pop(get_process_plan_service, None)
        app.dependency_overrides.pop(own_resources, None)
