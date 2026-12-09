"""Fixtures for the Module 3 API tests (real seeded database from `tooling_db`)."""

import asyncio
import uuid

import psycopg
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.testclient import TestClient


@pytest.fixture
def tooling_client(tooling_db):
    """The app with every Module 3 endpoint pointed at the temporary tooling database."""
    from app.core import db as core_db
    from app.main import app
    from app.services.shop.common import get_tooling_sessions

    # NullPool: no connection outlives the test client's event loop
    engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.dependency_overrides[get_tooling_sessions] = lambda: sessions
    try:
        with TestClient(app) as client:
            yield client
            # startup (Module 1's stale-upload sweep) pooled a main-engine connection on this
            # client's event loop; close it there, not at garbage collection after the loop died
            client.portal.call(core_db.engine.dispose)
    finally:
        app.dependency_overrides.pop(get_tooling_sessions, None)
        asyncio.run(engine.dispose())


@pytest.fixture
def db(tooling_db):
    """A plain connection to the temporary tooling database (autocommit)."""
    with psycopg.connect(tooling_db.dsn, autocommit=True) as conn:
        yield conn


@pytest.fixture
def shop(db):
    """A fresh empty shop for one test; deleted afterwards with everything it owns."""
    code = f"TEST-{uuid.uuid4().hex[:8].upper()}"
    db.execute(
        "INSERT INTO shops (shop_code, name, is_sample, is_default) VALUES (%s, %s, true, false)",
        (code, "Module 3 test shop"),
    )
    yield code
    db.execute("DELETE FROM shops WHERE shop_code = %s", (code,))  # cascades inventory and events
    # custom machines made by the test (other tests count the catalogue)
    db.execute(
        "DELETE FROM machines m WHERE m.origin = 'user_entered' "
        "AND NOT EXISTS (SELECT 1 FROM shop_machines s WHERE s.machine_code = m.machine_code)"
    )
