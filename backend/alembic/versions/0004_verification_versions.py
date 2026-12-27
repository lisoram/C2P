"""Module 2: confirmed versions; a verified drawing can be edited again

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-07 12:00:00.000000+05:30

Each confirm stores a snapshot in verification_versions. Verifications confirmed
before this migration become version 1.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("verifications", sa.Column("confirmed_version", sa.Integer(), nullable=True))
    op.create_table(
        "verification_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "verification_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("verifications.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("verified_json", postgresql.JSONB(), nullable=False),
        sa.Column("verified_by", sa.Text(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("verification_id", "version",
                            name="uq_verification_versions_version"),
    )
    op.execute("""
        INSERT INTO verification_versions
            (id, verification_id, version, verified_json, verified_by, verified_at)
        SELECT gen_random_uuid(), id, 1, verified_json, verified_by, verified_at
        FROM verifications WHERE status = 'confirmed'
    """)
    op.execute("UPDATE verifications SET confirmed_version = 1 WHERE status = 'confirmed'")


def downgrade() -> None:
    # A reopened draft is dropped: the row goes back to its latest confirmed version.
    op.execute("""
        UPDATE verifications v
        SET verified_json = vv.verified_json, status = 'confirmed',
            verified_by = vv.verified_by, verified_at = vv.verified_at
        FROM verification_versions vv
        WHERE vv.verification_id = v.id AND vv.version = v.confirmed_version
    """)
    op.drop_table("verification_versions")
    op.drop_column("verifications", "confirmed_version")
