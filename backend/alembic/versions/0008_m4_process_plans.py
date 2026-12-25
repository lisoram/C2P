"""Module 4: saved process plans (one row per plan version)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-22 12:00:00.000000+05:30

process_plans
    One row per plan version (1, 2, ... per drawing, never reused). status:
        draft      editable (at most one per drawing)
        approved   final: a trigger refuses any update or delete
        discarded  a draft given up; kept so its version number is never reused; final too
    The plan was computed from a confirmed part model (part_model_id + part_model_version)
    in a shop (shop_code) as of the shop's last availability change (availability_as_of).
    generated_json is that computed result, written once; plan_json is the editable plan.
    Editing an approved version creates the next version as a draft (based_on_version).

    shop_code has no foreign key, for the reason Module 2.5 gives for
    stock_catalog.material_code: `load_seed --reset` truncates the tooling tables with
    CASCADE and would delete the plans.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FINAL_FUNCTION = """
CREATE FUNCTION process_plans_final_is_final() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'process plan % version % is % and cannot be changed or deleted',
        OLD.drawing_id, OLD.version, OLD.status
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$
"""

FINAL_TRIGGER = """
CREATE TRIGGER process_plans_final_is_final
BEFORE UPDATE OR DELETE ON process_plans
FOR EACH ROW WHEN (OLD.status IN ('approved', 'discarded'))
EXECUTE FUNCTION process_plans_final_is_final()
"""


def upgrade() -> None:
    op.create_table(
        "process_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "drawing_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("drawings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("based_on_version", sa.Integer(), nullable=True),
        sa.Column(
            "part_model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("part_models.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("part_model_version", sa.Integer(), nullable=False),
        sa.Column("shop_code", sa.Text(), nullable=False),
        sa.Column("availability_as_of", sa.DateTime(timezone=True), nullable=True),
        sa.Column("planned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("generated_json", postgresql.JSONB(), nullable=False),
        sa.Column("plan_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "edit_log", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.Text(), nullable=True),
        sa.Column("approval_json", postgresql.JSONB(), nullable=True),
        sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discarded_by", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("drawing_id", "version", name="uq_process_plans_drawing_version"),
        sa.CheckConstraint("version >= 1", name="ck_process_plans_version"),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'discarded')", name="ck_process_plans_status"
        ),
        sa.CheckConstraint(
            "(status = 'approved') = (approved_at IS NOT NULL AND approval_json IS NOT NULL)",
            name="ck_process_plans_approved",
        ),
        sa.CheckConstraint(
            "(status = 'discarded') = (discarded_at IS NOT NULL)",
            name="ck_process_plans_discarded",
        ),
        sa.CheckConstraint(
            "based_on_version IS NULL OR based_on_version < version",
            name="ck_process_plans_based_on",
        ),
    )
    op.create_index(
        "uq_process_plans_one_draft",
        "process_plans",
        ["drawing_id"],
        unique=True,
        postgresql_where=sa.text("status = 'draft'"),
    )
    op.execute(FINAL_FUNCTION)
    op.execute(FINAL_TRIGGER)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS process_plans_final_is_final ON process_plans")
    op.execute("DROP FUNCTION IF EXISTS process_plans_final_is_final()")
    op.drop_index("uq_process_plans_one_draft", table_name="process_plans")
    op.drop_table("process_plans")
