"""Module 1: upload & extraction columns on drawings, new extractions table

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29 12:00:00.000000+05:30

Note: the new NOT NULL columns on `drawings` have no server default. Module 0
never inserted rows, so the table is expected to be empty. If it isn't, this
migration fails loudly instead of inventing values.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("drawings", sa.Column("file_name", sa.Text(), nullable=False))
    op.add_column("drawings", sa.Column("file_type", sa.Text(), nullable=False))
    op.add_column("drawings", sa.Column("mongo_file_id", sa.Text(), nullable=False))
    op.add_column(
        "drawings",
        sa.Column("status", sa.Text(), nullable=False, server_default="uploaded"),
    )
    op.add_column("drawings", sa.Column("error_code", sa.Text(), nullable=True))
    op.add_column("drawings", sa.Column("error_detail", sa.Text(), nullable=True))
    op.add_column(
        "drawings", sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        "ck_drawings_status", "drawings", "status IN ('uploaded', 'extracted', 'failed')"
    )

    op.create_table(
        "extractions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "drawing_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("drawings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("raw_json", postgresql.JSONB(), nullable=False),
        sa.Column("checks_json", postgresql.JSONB(), nullable=False),
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_extractions_drawing_id", "extractions", ["drawing_id"])


def downgrade() -> None:
    op.drop_index("ix_extractions_drawing_id", table_name="extractions")
    op.drop_table("extractions")
    op.drop_constraint("ck_drawings_status", "drawings", type_="check")
    for col in (
        "extracted_at", "error_detail", "error_code", "status",
        "mongo_file_id", "file_type", "file_name",
    ):
        op.drop_column("drawings", col)
