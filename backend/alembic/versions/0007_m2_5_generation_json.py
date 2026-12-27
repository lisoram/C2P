"""Module 2.5: part_models.generation_json (what generation produced besides the model)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-17 12:00:00.000000+05:30

{"model": ..., "prompt_version": ..., "rejected_features": [...], "notes": [...]}
Written once with the version; GET returns the rejected features so the user can add them by
hand. Rows that existed before get {} (none outside test databases).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "part_models",
        sa.Column(
            "generation_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("part_models", "generation_json")
