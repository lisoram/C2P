"""
Module 2.5 Phase D: migration 0016 gives a database already loaded with the tooling seed the
new COUNTERBORED_HOLE attributes (hole_depth, through), and its downgrade takes them away.
Run on a database of its own. Skipped when Postgres cannot be reached (see tests/conftest.py).
"""

import uuid
from pathlib import Path
from unittest.mock import patch

import psycopg
from alembic.config import Config

from alembic import command
from app.core.config import settings
from scripts.tooling_db import run

BACKEND = Path(__file__).resolve().parents[2]

OLD = ["cbore_diameter", "cbore_depth", "hole_diameter"]
NEW = [*OLD, "hole_depth", "through"]


def test_migration_0016_updates_a_loaded_database_and_downgrades(tooling_db):
    base = tooling_db.dsn.rsplit("/", 1)[0]
    name = f"c2p_test_cbore_{uuid.uuid4().hex[:8]}"

    def optional() -> list[str]:
        with psycopg.connect(f"{base}/{name}") as conn:
            return conn.execute(
                "SELECT optional_attributes FROM feature_types "
                "WHERE feature_type = 'COUNTERBORED_HOLE'"
            ).fetchone()[0]

    with psycopg.connect(f"{base}/postgres", autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
        try:
            with (patch.object(settings, "POSTGRES_DB", name),
                  patch.object(settings, "POSTGRES_PORT", tooling_db.port),
                  patch("logging.config.fileConfig")):  # fmt: skip
                config = Config(str(BACKEND / "alembic.ini"))
                config.set_main_option("script_location", str(BACKEND / "alembic"))
                command.upgrade(config, "head")  # no seed yet: 0016 changes nothing
                assert run("load", [], dsn=f"{base}/{name}") == 0
                assert optional() == NEW  # the new seed
                command.downgrade(config, "0015")
                assert optional() == OLD  # a database loaded before Phase D
                command.upgrade(config, "head")
                assert optional() == NEW
                command.downgrade(config, "0015")
                command.upgrade(config, "head")
                assert optional() == NEW  # added once, never twice
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
