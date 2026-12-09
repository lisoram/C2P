"""
Module 3, Phase 0: the tooling database in the repo. Migration 0005 + seed load on a
fresh database (the session fixture `tooling_db`), then the delivered checks:
validate_db.py (exit 0) and demo_scenarios.py --check (24/24).
"""

import psycopg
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
