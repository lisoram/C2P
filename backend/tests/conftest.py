"""
Root conftest.py for the backend test suite.

Sets required environment variables BEFORE any app module is imported.
This is necessary because pydantic-settings instantiates Settings() at
module load time (as a module-level singleton in app.core.config).

These are dummy values — no real services are contacted in unit/integration
tests (all external clients are mocked).
"""

import os

# Set env vars before any app import happens (pytest_configure runs first)
def pytest_configure(config):
    test_env = {
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PORT": "5432",
        "POSTGRES_DB": "c2p_test",
        "POSTGRES_USER": "c2p",
        "POSTGRES_PASSWORD": "c2p_secret",
        "MONGODB_URI": "mongodb://c2p:c2p_secret@localhost:27017",
        "MONGODB_DB": "c2p_test",
        "QDRANT_HOST": "localhost",
        "QDRANT_PORT": "6333",
        "QDRANT_COLLECTION": "drawings",
        "QDRANT_VECTOR_SIZE": "768",
        "GEMINI_API_KEY": "test-key-not-real",
        "GEMINI_MODEL": "gemini-3.5-flash-lite",
        "APP_ENV": "test",
        "LOG_LEVEL": "WARNING",
    }
    for key, value in test_env.items():
        os.environ.setdefault(key, value)


# ── Module 3: one real, seeded tooling database per test run ─────────────────
# Module 3's logic lives largely in SQL (catalogue search, the warnings view, kit
# merging), so its tests run against a real Postgres: a temporary database, migrated
# and seeded once per run, dropped at the end. The application database is never
# touched. Tests that need it are skipped when Postgres can't be reached.
#
# Postgres: host/user/password as below; the port is LIVE_POSTGRES_PORT, else
# POSTGRES_PORT from backend/.env (5433 with the project's docker-compose), else 5432.

import uuid as _uuid
from dataclasses import dataclass as _dataclass
from pathlib import Path as _Path
from unittest.mock import patch as _patch

import pytest as _pytest

_BACKEND = _Path(__file__).resolve().parents[1]


def _postgres_port() -> int:
    if os.getenv("LIVE_POSTGRES_PORT"):
        return int(os.environ["LIVE_POSTGRES_PORT"])
    from dotenv import dotenv_values

    return int(dotenv_values(_BACKEND / ".env").get("POSTGRES_PORT") or 5432)


@_dataclass(frozen=True)
class ToolingDatabase:
    name: str
    port: int
    dsn: str          # plain postgresql:// (psycopg, the tooling scripts)
    dsn_async: str    # postgresql+asyncpg:// (the app's engine)


@_pytest.fixture(scope="session")
def tooling_db():
    import psycopg
    from alembic import command
    from alembic.config import Config

    from app.core.config import settings

    port = _postgres_port()
    base = f"postgresql://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}@{settings.POSTGRES_HOST}:{port}"
    try:
        admin = psycopg.connect(f"{base}/postgres", autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as exc:
        _pytest.skip(f"Module 3 tests need Postgres on port {port} (docker compose up): {exc}")

    name = f"c2p_test_m3_{_uuid.uuid4().hex[:8]}"
    admin.execute(f'CREATE DATABASE "{name}"')
    try:
        # alembic/env.py calls fileConfig, which would silence the app loggers
        with (_patch.object(settings, "POSTGRES_DB", name), _patch.object(settings, "POSTGRES_PORT", port),
              _patch("logging.config.fileConfig")):
            config = Config(str(_BACKEND / "alembic.ini"))
            config.set_main_option("script_location", str(_BACKEND / "alembic"))
            command.upgrade(config, "head")
        db = ToolingDatabase(name=name, port=port, dsn=f"{base}/{name}",
                             dsn_async=f"{base.replace('postgresql://', 'postgresql+asyncpg://')}/{name}")
        from scripts.tooling_db import run as _run_tooling_script

        if _run_tooling_script("load", [], dsn=db.dsn) != 0:
            _pytest.fail("load_seed.py failed on the test database")
        yield db
    finally:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()


# ── logins: the API is locked, and most tests are not about the lock ─────────
class _AnyShop:
    """UserShops with the lock open: the test user's shop is DEV-SHARED, any code is theirs."""

    async def mine(self):
        return "DEV-SHARED"

    async def require(self, shop_code):
        return shop_code


@_pytest.fixture(autouse=True)
def logged_in(request):
    """Every test calls the API as this user, with the lock open. Tests of logins and
    ownership are marked `real_auth` and get the real thing."""
    if request.node.get_closest_marker("real_auth"):
        shared = (request.getfixturevalue("tooling_db")
                  if "tooling_db" in request.fixturenames else None)
        yield None
        if shared:  # signing up makes a shop; other tests count the seed's shops
            import psycopg

            with psycopg.connect(shared.dsn) as conn:
                conn.execute("DELETE FROM shops WHERE owner_id IS NOT NULL")
        return
    from app.api.v1.auth import require_user
    from app.api.v1.guard import guard
    from app.api.v1.ownership import get_user_shops, own_resources
    from app.main import app
    from app.models.user import User

    from tests.logins import TEST_USER_ID

    user = User(id=TEST_USER_ID, name="Test User", email="test.user@example.com")
    app.dependency_overrides[guard] = lambda: None
    app.dependency_overrides[own_resources] = lambda: None
    app.dependency_overrides[get_user_shops] = _AnyShop
    app.dependency_overrides[require_user] = lambda: user
    yield user
    app.dependency_overrides.pop(guard, None)
    app.dependency_overrides.pop(own_resources, None)
    app.dependency_overrides.pop(get_user_shops, None)
    app.dependency_overrides.pop(require_user, None)
