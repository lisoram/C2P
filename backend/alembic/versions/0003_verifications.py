"""Module 2: verifications table; drawings.status gains 'verified'

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03 21:00:00.000000+05:30

Downgrade note: drawings that are 'verified' go back to 'extracted', and all
verification data is dropped. Points already in Qdrant are not removed.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_drawings_status", "drawings", type_="check")
    op.create_check_constraint(
        "ck_drawings_status", "drawings",
        "status IN ('uploaded', 'extracted', 'failed', 'verified')",
    )

    op.create_table(
        "verifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "drawing_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("drawings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "extraction_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("extractions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("verified_json", postgresql.JSONB(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("verified_by", sa.Text(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("drawing_id", name="uq_verifications_drawing_id"),
        sa.CheckConstraint(
            "status IN ('pending', 'blocked_missing_fields', 'confirmed')",
            name="ck_verifications_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("verifications")
    op.execute("UPDATE drawings SET status = 'extracted' WHERE status = 'verified'")
    op.drop_constraint("ck_drawings_status", "drawings", type_="check")
    op.create_check_constraint(
        "ck_drawings_status", "drawings", "status IN ('uploaded', 'extracted', 'failed')"
    )
