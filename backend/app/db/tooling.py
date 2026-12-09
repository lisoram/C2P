"""
The Module 3 tooling database schema: app/db/sql/001_tooling_reference.sql, run by
migration 0005. Its tables are not SQLAlchemy models (the SQL file is the source of
truth, Module 4 depends on its names), so Alembic autogenerate must ignore them.
"""

import re
from pathlib import Path

TOOLING_SQL = Path(__file__).resolve().parent / "sql" / "001_tooling_reference.sql"
TOOLING_TABLES = frozenset(
    re.findall(r"CREATE TABLE (\w+)", TOOLING_SQL.read_text(encoding="utf-8")))


def include_object(obj, name, type_, reflected, compare_to) -> bool:
    """Alembic filter: skip tooling tables that exist only in the database."""
    return not (type_ == "table" and reflected and compare_to is None and name in TOOLING_TABLES)
