"""Module 4: the name a user gives a plan version

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-27 12:00:00.000000+05:30

process_plan_names
    One row per named plan version; an unnamed one has no row. It is a table of its own so
    that an approved or discarded plan can be named too: its process_plans row is never
    written (the trigger of migration 0008 stays as it was). A name copied or changed here
    changes nothing in the plan, its revision or its process sheet.

downgrade() drops the names.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "process_plan_names",
        sa.Column(
            "plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("process_plans.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("name", sa.String(60), nullable=False),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_process_plan_names_not_blank"),
    )


def downgrade() -> None:
    op.drop_table("process_plan_names")
