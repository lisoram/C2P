"""Shop check: the user checked their shop for a part model version before planning

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-27 18:00:00.000000+05:30

shop_checks
    One row per part model (part_model_id, primary key, cascades with the part model):
    checked_at and checked_by. A separate table because a confirmed part model row is final
    (trigger part_models_confirmed_is_final, 0006). A screen rule only (the step lock).

Existing plans: every part model that already has a process plan counts as checked, at its
earliest plan's created_at, by that plan's created_by (or "earlier plan" when empty), so
drawings planned before this migration do not lock.

downgrade() drops the table and the checks in it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "shop_checks",
        sa.Column(
            "part_model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("part_models.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checked_by", sa.Text(), nullable=False),
    )
    op.execute(
        """
        INSERT INTO shop_checks (part_model_id, checked_at, checked_by)
        SELECT DISTINCT ON (p.part_model_id)
               p.part_model_id, p.created_at, COALESCE(NULLIF(btrim(p.created_by), ''), 'earlier plan')
        FROM process_plans p
        ORDER BY p.part_model_id, p.created_at, p.version
        """
    )


def downgrade() -> None:
    op.drop_table("shop_checks")
