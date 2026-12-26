"""
Migration 0011 and scripts/assign_existing_data.py, on a database of their own: fill it at
0010, upgrade, give the old rows to one account. Skipped when Postgres cannot be reached
(see tests/conftest.py).
"""

import uuid
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest
from alembic.config import Config
from sqlalchemy import create_engine

from alembic import command
from app.core.config import settings
from scripts.assign_existing_data import Refused, assign
from scripts.tooling_db import run

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def before(tooling_db):
    """A loaded database at 0010 with two accounts, a drawing and a used DEV-SHARED."""
    base = tooling_db.dsn.rsplit("/", 1)[0]
    name = f"c2p_test_owner_{uuid.uuid4().hex[:8]}"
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
        migrate(command.upgrade, "head")
        assert run("load", [], dsn=dsn) == 0
        migrate(command.downgrade, "0010")
        users = {"asha": uuid.uuid4(), "ben": uuid.uuid4()}
        drawing = uuid.uuid4()
        with psycopg.connect(dsn) as conn:
            for who, user_id in users.items():
                conn.execute(
                    "INSERT INTO users (id, name, email, password_hash) VALUES (%s, %s, %s, 'x')",
                    (user_id, who, f"{who}@example.com"),
                )
            conn.execute(
                "INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at)"
                " VALUES (%s, 'old.png', 'png', 'f', 'uploaded', now())",
                (drawing,),
            )
            conn.execute(
                "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available)"
                " SELECT 'DEV-SHARED', tool_code, 2, 1 FROM tools ORDER BY tool_code LIMIT 3"
            )
        migrate(command.upgrade, "head")
        engine = create_engine(dsn.replace("postgresql://", "postgresql+psycopg://", 1))
        yield {"dsn": dsn, "engine": engine, "users": users, "drawing": drawing, "migrate": migrate}
        engine.dispose()
    finally:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()


def _all(before, sql):
    with psycopg.connect(before["dsn"]) as conn:
        return conn.execute(sql).fetchall()


def _state(before):
    return (
        _all(before, "SELECT shop_code, owner_id FROM shops ORDER BY 1"),
        _all(before, "SELECT id, owner_id FROM drawings ORDER BY 1"),
    )


def test_every_account_gets_an_empty_shop_and_old_rows_stay_unowned(before):
    shops, drawings = _state(before)
    own = {f"U-{u.hex}": u for u in before["users"].values()}
    assert dict(shops) == {"DEMO-BLR-01": None, "DEV-SHARED": None, **own}
    assert drawings == [(before["drawing"], None)]


def test_assign_gives_the_old_rows_to_one_account_and_can_run_again(before):
    asha = before["users"]["asha"]
    with before["engine"].begin() as db:
        result = assign(db, "ASHA@example.com")
    assert (result.drawings, result.drawing_ids) == (1, [str(before["drawing"])])

    shops, drawings = _state(before)
    assert drawings == [(before["drawing"], asha)]
    assert dict(shops)["DEV-SHARED"] == asha
    assert f"U-{asha.hex}" not in dict(shops)
    assert _all(before, "SELECT name FROM shops WHERE shop_code = 'DEV-SHARED'") == [("My shop",)]
    assert _all(before, "SELECT count(*) FROM shop_tool_inventory WHERE shop_code = 'DEV-SHARED'") == [(3,)]

    with before["engine"].begin() as db:
        again = assign(db, "asha@example.com")
    assert (again.drawings, again.drawing_ids) == (0, result.drawing_ids)
    assert _state(before) == (shops, drawings)


@pytest.mark.parametrize("case", ["unknown email", "another account has it", "own shop in use"])
def test_assign_refuses_and_changes_nothing(before, case):
    email = "asha@example.com"
    if case == "unknown email":
        email = "nobody@example.com"
    elif case == "another account has it":
        with before["engine"].begin() as db:
            assign(db, "ben@example.com")
    else:
        with psycopg.connect(before["dsn"]) as conn:
            conn.execute(
                "INSERT INTO shop_tool_inventory (shop_code, tool_code)"
                " SELECT %s, tool_code FROM tools LIMIT 1",
                (f"U-{before['users']['asha'].hex}",),
            )
    state = _state(before)
    with pytest.raises(Refused), before["engine"].begin() as db:
        assign(db, email)
    assert _state(before) == state


def test_downgrade_removes_only_the_unused_new_shops(before):
    asha = before["users"]["asha"]
    with psycopg.connect(before["dsn"]) as conn:
        conn.execute(
            "INSERT INTO shop_tool_inventory (shop_code, tool_code)"
            " SELECT %s, tool_code FROM tools LIMIT 1",
            (f"U-{asha.hex}",),
        )
    before["migrate"](command.downgrade, "0010")
    assert _all(before, "SELECT shop_code FROM shops ORDER BY 1") == [
        ("DEMO-BLR-01",), ("DEV-SHARED",), (f"U-{asha.hex}",)
    ]
    assert _all(before, "SELECT count(*) FROM drawings") == [(1,)]
    before["migrate"](command.upgrade, "head")
