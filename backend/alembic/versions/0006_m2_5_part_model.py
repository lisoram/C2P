"""Module 2.5: part model (features + stock) and the stock catalogue

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-11 12:00:00.000000+05:30

stock_catalog
    Raw material sizes the shop can buy. `material_code` is a tooling `materials`
    code (e.g. AL_6061_T6), deliberately WITHOUT a foreign key: `load_seed --reset`
    truncates `materials` with CASCADE and would empty this table too, and on a fresh
    database this migration runs before the tooling seed is loaded. A test checks that
    every code exists in `materials`. The sample rows are inserted here, with ids
    derived from their content (uuid5), so every database has the same ids.

part_models
    One row per generated version (1, 2, ... per drawing, never reused). It points at
    the confirmed verification SNAPSHOT it was built from (verification_versions), not
    the editable verifications row. Once confirmed, a row cannot be changed (trigger);
    Module 4 reads only confirmed rows.
"""

import json
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STOCK_ID_NAMESPACE = uuid.UUID("6f1c2b0e-25a0-4c5e-9d7a-2b5f0c3e8a11")

# (shape, material_code, dimensions in mm)
SAMPLE_STOCK = [
    ("block", "AL_6061_T6", {"x": 50, "y": 50, "z": 25}),
    ("block", "AL_6061_T6", {"x": 75, "y": 50, "z": 30}),
    ("block", "AL_6061_T6", {"x": 100, "y": 75, "z": 40}),
    ("block", "AL_6061_T6", {"x": 150, "y": 100, "z": 50}),
    ("plate", "AL_6061_T6", {"x": 200, "y": 150, "z": 12}),
    ("plate", "AL_6061_T6", {"x": 300, "y": 200, "z": 20}),
    ("round_bar", "AL_6061_T6", {"diameter": 25, "length": 100}),
    ("round_bar", "AL_6061_T6", {"diameter": 40, "length": 150}),
    ("round_bar", "AL_6061_T6", {"diameter": 63, "length": 200}),
    ("block", "AL_6082_T6", {"x": 100, "y": 100, "z": 50}),
    ("round_bar", "AL_6082_T6", {"diameter": 50, "length": 200}),
    ("block", "MS_E250", {"x": 50, "y": 50, "z": 25}),
    ("block", "MS_E250", {"x": 100, "y": 75, "z": 40}),
    ("block", "MS_E250", {"x": 150, "y": 100, "z": 50}),
    ("plate", "MS_E250", {"x": 200, "y": 150, "z": 10}),
    ("plate", "MS_E250", {"x": 300, "y": 200, "z": 16}),
    ("round_bar", "EN3B_C20", {"diameter": 25, "length": 150}),
    ("round_bar", "EN3B_C20", {"diameter": 50, "length": 200}),
    ("round_bar", "EN8_C40", {"diameter": 40, "length": 200}),
    ("round_bar", "EN8_C40", {"diameter": 63, "length": 250}),
]


def stock_id(shape: str, material_code: str, dimensions: dict) -> uuid.UUID:
    key = f"{shape}|{material_code}|{json.dumps(dimensions, sort_keys=True)}"
    return uuid.uuid5(STOCK_ID_NAMESPACE, key)


def _positive(key: str) -> str:
    return f"jsonb_typeof(dimensions->'{key}') = 'number' AND (dimensions->>'{key}')::numeric > 0"


# COALESCE: a missing key makes the expression NULL, and a CHECK passes on NULL.
STOCK_DIMENSIONS_CHECK = (
    "COALESCE("
    f"(shape IN ('block', 'plate') AND {_positive('x')} AND {_positive('y')} AND {_positive('z')}"
    " AND dimensions - 'x' - 'y' - 'z' = '{}'::jsonb)"
    f" OR (shape = 'round_bar' AND {_positive('diameter')} AND {_positive('length')}"
    " AND dimensions - 'diameter' - 'length' = '{}'::jsonb)"
    ", false)"
)

IMMUTABLE_FUNCTION = """
CREATE FUNCTION part_models_confirmed_is_final() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'part model % version % is confirmed and cannot be changed',
        OLD.drawing_id, OLD.version
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$
"""

IMMUTABLE_TRIGGER = """
CREATE TRIGGER part_models_confirmed_is_final
BEFORE UPDATE ON part_models
FOR EACH ROW WHEN (OLD.status = 'confirmed')
EXECUTE FUNCTION part_models_confirmed_is_final()
"""


def upgrade() -> None:
    stock = op.create_table(
        "stock_catalog",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("shape", sa.Text(), nullable=False),
        sa.Column("material_code", sa.Text(), nullable=False),
        sa.Column("dimensions", postgresql.JSONB(), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.CheckConstraint(
            "shape IN ('block', 'plate', 'round_bar')", name="ck_stock_catalog_shape"
        ),
        sa.CheckConstraint(STOCK_DIMENSIONS_CHECK, name="ck_stock_catalog_dimensions"),
        sa.UniqueConstraint("shape", "material_code", "dimensions", name="uq_stock_catalog_size"),
    )
    op.bulk_insert(
        stock,
        [
            {
                "id": stock_id(shape, code, dims),
                "shape": shape,
                "material_code": code,
                "dimensions": dims,
                "available": True,
            }
            for shape, code, dims in SAMPLE_STOCK
        ],
    )

    op.create_table(
        "part_models",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "drawing_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("drawings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("verification_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("verification_version", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("features_json", postgresql.JSONB(), nullable=False),
        sa.Column("stock_json", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("generated_by", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_by", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["verification_id", "verification_version"],
            ["verification_versions.verification_id", "verification_versions.version"],
            name="fk_part_models_verification_version",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("drawing_id", "version", name="uq_part_models_drawing_version"),
        sa.CheckConstraint("version >= 1", name="ck_part_models_version"),
        sa.CheckConstraint(
            "status IN ('draft', 'blocked_missing_fields', 'confirmed')",
            name="ck_part_models_status",
        ),
        sa.CheckConstraint(
            "(status = 'confirmed') = (confirmed_at IS NOT NULL)",
            name="ck_part_models_confirmed_at",
        ),
        sa.CheckConstraint(
            "status <> 'confirmed' OR stock_json IS NOT NULL",
            name="ck_part_models_confirmed_has_stock",
        ),
    )
    op.execute(IMMUTABLE_FUNCTION)
    op.execute(IMMUTABLE_TRIGGER)


def downgrade() -> None:
    op.drop_table("part_models")  # drops the trigger with it
    op.execute("DROP FUNCTION IF EXISTS part_models_confirmed_is_final()")
    op.drop_table("stock_catalog")
