"""
Module 4 change C1 (agreed 23 Dec 2026): migration 0009 brings a database already loaded with
the tooling seed to the seed of 23 Dec 2026 (CHAMFER_EDGE can be done on a lathe), and its
downgrade puts the old rows back. Run on a database of its own: migrate, load the seed,
down to 0008 (the old rows), up to head (the new rows, equal to the seed CSVs).
Skipped when Postgres cannot be reached (see tests/conftest.py).
"""

import csv
import uuid
from pathlib import Path
from unittest.mock import patch

import psycopg
from alembic.config import Config

from alembic import command
from app.core.config import settings
from scripts.tooling_db import run

BACKEND = Path(__file__).resolve().parents[2]
SEED = BACKEND.parent / "data" / "tooling" / "seed"

OLD = {
    "kind": "milling",
    "description": "Chamfer outside edges with a chamfer mill.",
    "tools": [("CHAMFER_MILL", 1), ("COUNTERSINK", 2)],
    "lathe": [],
}
NEW = {
    "kind": "both",
    "description": "Chamfer outside edges with a chamfer mill, or on a lathe with a turning insert.",
    "tools": [("CHAMFER_MILL", 1), ("TURN_INSERT_POS", 2), ("TURN_INSERT_NEG", 3),
              ("COUNTERSINK", 4)],
    "lathe": [("CNC_LATHE_2AX",)],
}  # fmt: skip


def _rows(conn) -> dict:
    return {
        "kind": conn.execute(
            "SELECT machine_kind FROM operation_types WHERE operation = 'CHAMFER_EDGE'"
        ).fetchone()[0],
        "description": conn.execute(
            "SELECT description FROM operation_types WHERE operation = 'CHAMFER_EDGE'"
        ).fetchone()[0],
        "tools": conn.execute(
            "SELECT tool_type, preference FROM operation_tool_types "
            "WHERE operation = 'CHAMFER_EDGE' ORDER BY preference"
        ).fetchall(),
        "lathe": conn.execute(
            "SELECT machine_type FROM machine_type_operations WHERE operation = 'CHAMFER_EDGE' "
            "AND machine_type = 'CNC_LATHE_2AX'"
        ).fetchall(),
    }


def _seed(name: str) -> list[dict]:
    with (SEED / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_the_seed_has_the_new_rows():
    op = next(r for r in _seed("15_operation_types.csv") if r["operation"] == "CHAMFER_EDGE")
    assert op["machine_kind"] == "both"
    assert op["description"] == NEW["description"]
    tools = [(r["tool_type"], int(r["preference"]))
             for r in _seed("16_operation_tool_types.csv") if r["operation"] == "CHAMFER_EDGE"]  # fmt: skip
    assert sorted(tools, key=lambda t: t[1]) == NEW["tools"]
    lathes = {r["machine_type"] for r in _seed("23_machine_type_operations.csv")
              if r["operation"] == "CHAMFER_EDGE"}  # fmt: skip
    assert {"CNC_LATHE_2AX", "TURN_MILL"} <= lathes


def test_migration_0009_updates_a_loaded_database_and_downgrades(tooling_db):
    base = tooling_db.dsn.rsplit("/", 1)[0]
    name = f"c2p_test_c1_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(f"{base}/postgres", autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
        try:
            with (patch.object(settings, "POSTGRES_DB", name),
                  patch.object(settings, "POSTGRES_PORT", tooling_db.port),
                  patch("logging.config.fileConfig")):  # fmt: skip
                config = Config(str(BACKEND / "alembic.ini"))
                config.set_main_option("script_location", str(BACKEND / "alembic"))
                command.upgrade(config, "head")  # no seed yet: 0009 changes nothing
                with psycopg.connect(f"{base}/{name}") as conn:
                    assert conn.execute("SELECT count(*) FROM operation_types").fetchone()[0] == 0
                assert run("load", [], dsn=f"{base}/{name}") == 0
                with psycopg.connect(f"{base}/{name}") as conn:
                    assert _rows(conn) == NEW  # the new seed
                command.downgrade(config, "0008")
                with psycopg.connect(f"{base}/{name}") as conn:
                    assert _rows(conn) == OLD  # a database loaded before C1
                command.upgrade(config, "head")
                with psycopg.connect(f"{base}/{name}") as conn:
                    assert _rows(conn) == NEW
                    note = conn.execute(
                        "SELECT note FROM operation_tool_types WHERE operation = 'CHAMFER_EDGE' "
                        "AND tool_type = 'TURN_INSERT_POS'"
                    ).fetchone()[0]
                    assert note == "on a lathe"  # as the seed CSV
                command.upgrade(config, "head")  # running it again changes nothing
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
