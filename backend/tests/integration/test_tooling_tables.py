"""app/db/tooling_tables.py must describe the real tables exactly (spec rule: never rename)."""

from sqlalchemy import create_engine, inspect

from app.db.tooling_tables import tooling_metadata


def test_core_descriptions_match_the_database(tooling_db):
    engine = create_engine(tooling_db.dsn.replace("postgresql://", "postgresql+psycopg2://", 1))
    try:
        inspector = inspect(engine)
        views = set(inspector.get_view_names())
        for table in tooling_metadata.tables.values():
            assert table.name in views or inspector.has_table(table.name), table.name
            real = [c["name"] for c in inspector.get_columns(table.name)]
            assert [c.name for c in table.columns] == real, table.name
            if table.name not in views:
                real_pk = inspector.get_pk_constraint(table.name)["constrained_columns"]
                assert sorted(c.name for c in table.primary_key) == sorted(real_pk), table.name
    finally:
        engine.dispose()
