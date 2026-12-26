"""
Migration 0012 (projects) on a database of its own: fill it at 0011, upgrade, check where the
drawings went and what the database now refuses. Skipped when Postgres cannot be reached
(see tests/conftest.py).
"""

import asyncio
import uuid
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.config import settings
from app.services import drawing_repository
from scripts.assign_existing_data import assign

BACKEND = Path(__file__).resolve().parents[2]
NEW_DRAWING = (
    "INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at, owner_id)"
    " VALUES (%s, %s, 'png', 'f', 'uploaded', %s, %s)"
)


@pytest.fixture
def before(tooling_db):
    """At 0011: Asha has two drawings, Ben one, Cara none, and one drawing has no owner."""
    base = tooling_db.dsn.rsplit("/", 1)[0]
    name = f"c2p_test_proj_{uuid.uuid4().hex[:8]}"
    dsn = f"{base}/{name}"
    admin = psycopg.connect(f"{base}/postgres", autocommit=True)
    admin.execute(f'CREATE DATABASE "{name}"')
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))

    def migrate(step, revision):
        with patch.object(settings, "POSTGRES_DB", name), patch.object(
            settings, "POSTGRES_PORT", tooling_db.port
        ), patch("logging.config.fileConfig"):
            step(config, revision)

    try:
        migrate(command.upgrade, "0011")
        users = {who: uuid.uuid4() for who in ("asha", "ben", "cara")}
        drawings = {who: uuid.uuid4() for who in ("asha1", "asha2", "ben1", "nobody")}
        with psycopg.connect(dsn) as conn:
            for who, user_id in users.items():
                conn.execute(
                    "INSERT INTO users (id, name, email, password_hash) VALUES (%s, %s, %s, 'x')",
                    (user_id, who, f"{who}@example.com"),
                )
            for key, day in (("asha1", 1), ("asha2", 5), ("ben1", 3), ("nobody", 2)):
                conn.execute(
                    NEW_DRAWING,
                    (drawings[key], f"{key}.png", f"2026-01-0{day}T10:00:00+05:30",
                     users.get(key[:-1])),
                )
        migrate(command.upgrade, "head")
        yield {"dsn": dsn, "users": users, "drawings": drawings, "migrate": migrate,
               "dsn_async": dsn.replace("postgresql://", "postgresql+asyncpg://")}
    finally:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()


def rows(before, sql, *args):
    with psycopg.connect(before["dsn"]) as conn:
        return conn.execute(sql, args).fetchall()


def where_are_the_drawings(before):
    """file name -> (project name, project owner), or None for a drawing in no project."""
    found = rows(before, "SELECT d.file_name, p.name, p.owner_id FROM drawings d"
                         " LEFT JOIN projects p ON p.id = d.project_id")
    return {f: None if n is None else (n, o) for f, n, o in found}


def test_old_drawings_go_into_their_owners_earlier_drawings(before):
    asha, ben = before["users"]["asha"], before["users"]["ben"]
    assert where_are_the_drawings(before) == {
        "asha1.png": ("Earlier drawings", asha),
        "asha2.png": ("Earlier drawings", asha),
        "ben1.png": ("Earlier drawings", ben),
        "nobody.png": None,
    }
    # one each, and none for Cara, who has no drawings
    assert sorted(o for (o,) in rows(before, "SELECT owner_id FROM projects")) == sorted([asha, ben])
    dates = rows(before, "SELECT created_at, updated_at FROM projects WHERE owner_id = %s", asha)
    assert [(c.day, u.day) for c, u in dates] == [(1, 5)]


@pytest.mark.parametrize("change", ["someone else's project", "no project", "a project but no owner"])
def test_the_database_keeps_a_drawing_in_its_owners_project(before, change):
    drawing = before["drawings"]["asha1"]
    bens = rows(before, "SELECT id FROM projects WHERE owner_id = %s", before["users"]["ben"])[0][0]
    sql, args = {
        "someone else's project": ("project_id = %s", (bens,)),
        "no project": ("project_id = NULL", ()),
        "a project but no owner": ("owner_id = NULL", ()),
    }[change]
    with pytest.raises(psycopg.errors.IntegrityError):
        rows(before, f"UPDATE drawings SET {sql} WHERE id = %s RETURNING id", *args, drawing)


def test_assign_puts_ownerless_drawings_into_the_same_project(before):
    asha = before["users"]["asha"]
    engine = create_engine(before["dsn"].replace("postgresql://", "postgresql+psycopg://", 1))
    with engine.begin() as db:
        result = assign(db, "asha@example.com")
    with engine.begin() as db:
        assert assign(db, "asha@example.com").drawings == 0
    engine.dispose()
    assert result.drawings == 1
    assert where_are_the_drawings(before)["nobody.png"] == ("Earlier drawings", asha)
    assert rows(before, "SELECT count(*) FROM projects WHERE owner_id = %s", asha) == [(1,)]


def test_an_upload_goes_into_earlier_drawings_made_once(before, monkeypatch):
    cara = before["users"]["cara"]
    engine = create_async_engine(before["dsn_async"], poolclass=NullPool)
    monkeypatch.setattr(drawing_repository, "AsyncSessionLocal",
                        async_sessionmaker(engine, expire_on_commit=False))
    repo = drawing_repository.DrawingRepository()

    async def upload_two_at_once():
        try:
            return await asyncio.gather(*(
                repo.create(file_name=f"c{i}.png", file_type="png", mongo_file_id="f",
                            owner_id=cara)
                for i in (1, 2)
            ))
        finally:
            await engine.dispose()

    one, two = asyncio.run(upload_two_at_once())
    assert one.project_id == two.project_id is not None
    assert rows(before, "SELECT name FROM projects WHERE owner_id = %s", cara) == [
        ("Earlier drawings",)
    ]


def test_downgrade_keeps_the_drawings(before):
    before["migrate"](command.downgrade, "0011")
    assert rows(before, "SELECT count(*) FROM drawings") == [(4,)]
    assert rows(before, "SELECT to_regclass('projects')") == [(None,)]
    before["migrate"](command.upgrade, "head")
    assert rows(before, "SELECT count(*) FROM drawings WHERE project_id IS NOT NULL") == [(3,)]
