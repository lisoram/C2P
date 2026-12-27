"""Module 3: tooling reference database (catalogue, process knowledge, shop inventory)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09 12:00:00.000000+05:30

Runs backend/app/db/sql/001_tooling_reference.sql, the schema delivered with the
tooling database (c2p-tooling-db). Table and column names come from that file and
must not be changed here: Module 4 depends on them.

Seed data is NOT part of this migration. After `alembic upgrade head`, load it once:
    python tools/tooling_db/load_seed.py
(see docs/modules/03-module-3-shop-setup.md).

The tables are not SQLAlchemy models, so alembic/env.py excludes them from
autogenerate (otherwise it would propose dropping them).
"""

from pathlib import Path
from typing import Sequence, Union

from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SQL_FILE = (Path(__file__).resolve().parents[2]
            / "app" / "db" / "sql" / "001_tooling_reference.sql")

TABLES_REVERSE_ORDER = [
    "tool_requests", "starter_kit_machines", "starter_kit_tools", "starter_kits",
    "inventory_events", "shop_tool_inventory", "shop_machines", "shops", "machines",
    "machine_type_operations", "machine_types", "cutting_data", "material_cutting_classes",
    "rule_operations", "feature_operation_rules", "process_capability",
    "operation_tool_types", "operation_types", "feature_types", "tool_material_suitability",
    "tools", "tool_types", "tool_substrates", "ream_allowances", "fastener_holes",
    "metric_threads", "iso13399_parameters", "material_aliases", "materials",
    "vdi_material_groups", "iso_material_groups", "data_sources",
]


def upgrade() -> None:
    op.execute(SQL_FILE.read_text(encoding="utf-8"))


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS shop_inventory_warnings")
    for table in TABLES_REVERSE_ORDER:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
