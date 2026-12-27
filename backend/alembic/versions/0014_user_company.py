"""Profile: where a user works

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-27 12:30:00.000000+05:30

users.company
    "Company or workshop" on the Profile page. Optional; null means not given.

downgrade() drops the column and what was typed in it.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("company", sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "company")
