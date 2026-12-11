"""
Module 3, Phase 0: the tooling database in the repo. Migration 0005 + seed load on a
fresh database (the session fixture `tooling_db`), then the delivered checks:
validate_db.py (exit 0) and demo_scenarios.py --check (24/24).
"""

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

import app.models.drawing  # registers the app's models on Base.metadata
import app.models.verification  # noqa: F401
from app.core.db import Base
from app.db.tooling import TOOLING_TABLES, include_object
from scripts.tooling_db import run


def count(db, table: str) -> int:
    with psycopg.connect(db.dsn) as conn:
        return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_seed_loaded(tooling_db):
    assert count(tooling_db, "tools") == 5413
    assert count(tooling_db, "tools WHERE origin = 'generic_standard'") == 641
    assert count(tooling_db, "tool_types") == 46
    assert count(tooling_db, "machines") == 9
    assert count(tooling_db, "shops") == 2
    assert count(tooling_db, "starter_kits") == 1
    assert count(tooling_db, "shops WHERE is_default AND shop_code = 'DEV-SHARED'") == 1
    assert count(tooling_db, "shop_tool_inventory WHERE shop_code = 'DEV-SHARED'") == 0


def test_validate_db_passes(tooling_db):
    assert run("validate", [], dsn=tooling_db.dsn) == 0


def test_demo_scenarios_all_pick_the_expected_rule(tooling_db):
    assert run("demo", ["--check"], dsn=tooling_db.dsn) == 0


def test_autogenerate_never_proposes_dropping_tooling_tables(tooling_db):
    assert len(TOOLING_TABLES) == 32
    engine = create_engine(tooling_db.dsn.replace("postgresql://", "postgresql+psycopg2://", 1))
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"include_object": include_object})
            diffs = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()
    dropped = {d[1].name for d in diffs if isinstance(d, tuple) and d[0] == "remove_table"}
    assert not dropped & TOOLING_TABLES


# ── things Module 3 must leave alone ─────────────────────────────────────────
def test_tool_requests_exists_untouched_and_unused(tooling_db):
    """Future scope ("my tool isn't in the catalogue"): the table stays exactly as the SQL
    file defines it, nothing writes to it, and no app code refers to it."""
    import re
    from pathlib import Path

    from app.db.tooling import TOOLING_SQL

    sql = TOOLING_SQL.read_text("utf-8")
    block = re.search(r"CREATE TABLE tool_requests \((.*?)\n\);", sql, re.DOTALL)
    declared = [
        line.split()[0]
        for line in block.group(1).splitlines()
        if line.strip() and not line.strip().startswith(("--", "PRIMARY", "UNIQUE", "CHECK"))
    ]
    with psycopg.connect(tooling_db.dsn) as conn:
        actual = [
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'tool_requests' ORDER BY ordinal_position"
            ).fetchall()
        ]
    assert actual == declared and "request_id" in actual
    assert count(tooling_db, "tool_requests") == 0  # this file runs after the shop API tests
    app_dir = Path(__file__).resolve().parents[2] / "app"
    users = [p for p in app_dir.rglob("*.py") if "tool_requests" in p.read_text("utf-8")]
    assert users == []


USER_DATA = {
    "tools": (
        (
            "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available) "
            "VALUES ('DEV-SHARED', 'DRL-HSSE-JOB-01.00', 2, 2)"
        ),
        "DELETE FROM shop_tool_inventory WHERE shop_code = 'DEV-SHARED'",
    ),
    "machines only": (
        (
            "INSERT INTO shop_machines (shop_code, machine_code, qty_owned, qty_available) "
            "VALUES ('DEV-SHARED', 'LMW-SMARTXPRS', 1, 1)"
        ),
        "DELETE FROM shop_machines WHERE shop_code = 'DEV-SHARED'",
    ),
    "user-entered machine": (  # owned by no one, still user data
        (
            "INSERT INTO machines (machine_code, machine_type, origin, model, source_id) "
            "VALUES ('USR-TEST-GUARD-000000', 'VMC_3AX', 'user_entered', "
            "'Guard test', 'USER-ENTERED')"
        ),
        "DELETE FROM machines WHERE machine_code = 'USR-TEST-GUARD-000000'",
    ),
}


@pytest.mark.parametrize("kind", list(USER_DATA))
def test_reset_refuses_while_user_data_exists(tooling_db, kind, capfd):
    add, remove = USER_DATA[kind]
    with psycopg.connect(tooling_db.dsn, autocommit=True) as conn:
        conn.execute(add)
        try:
            assert run("load", ["--reset"], dsn=tooling_db.dsn) != 0  # no --force: refused
            assert "refusing --reset" in capfd.readouterr().err
            assert count(tooling_db, "tools") == 5413  # nothing was truncated
            assert count(tooling_db, "shops") >= 2
        finally:
            conn.execute(remove)
    assert count(tooling_db, "shop_tool_inventory WHERE shop_code = 'DEV-SHARED'") == 0
