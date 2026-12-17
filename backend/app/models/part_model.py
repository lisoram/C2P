"""
Module 2.5: the part model (features + stock) built from a confirmed verification.

status lifecycle (one row per version):
    draft <-> blocked_missing_fields  ->  confirmed (final: a trigger refuses any update)

Each generation writes a new version (1, 2, ... per drawing; never reused or renumbered).
A part model points at the confirmed verification SNAPSHOT it was built from
(verification_versions: verification_id + version), so reopening the verification for
editing does not change what the part model was based on. Module 4 reads only confirmed
part models.

stock_catalog.material_code is a tooling `materials` code without a foreign key; see
alembic/versions/0006_m2_5_part_model.py for why.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

PART_MODEL_STATUSES = ("draft", "blocked_missing_fields", "confirmed")
STOCK_SHAPES = ("block", "plate", "round_bar")


class StockCatalogItem(Base):
    __tablename__ = "stock_catalog"
    __table_args__ = (
        CheckConstraint("shape IN ('block', 'plate', 'round_bar')", name="ck_stock_catalog_shape"),
        # ck_stock_catalog_dimensions (keys per shape, positive numbers) lives in the migration.
        UniqueConstraint("shape", "material_code", "dimensions", name="uq_stock_catalog_size"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    shape: Mapped[str] = mapped_column(Text, nullable=False)
    material_code: Mapped[str] = mapped_column(Text, nullable=False)
    dimensions: Mapped[dict] = mapped_column(
        JSONB, nullable=False
    )  # mm: {x,y,z} | {diameter,length}
    available: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())


class PartModel(Base):
    __tablename__ = "part_models"
    __table_args__ = (
        ForeignKeyConstraint(
            ["verification_id", "verification_version"],
            ["verification_versions.verification_id", "verification_versions.version"],
            name="fk_part_models_verification_version",
            ondelete="CASCADE",
        ),
        UniqueConstraint("drawing_id", "version", name="uq_part_models_drawing_version"),
        CheckConstraint("version >= 1", name="ck_part_models_version"),
        CheckConstraint(
            "status IN ('draft', 'blocked_missing_fields', 'confirmed')",
            name="ck_part_models_status",
        ),
        CheckConstraint(
            "(status = 'confirmed') = (confirmed_at IS NOT NULL)",
            name="ck_part_models_confirmed_at",
        ),
        CheckConstraint(
            "status <> 'confirmed' OR stock_json IS NOT NULL",
            name="ck_part_models_confirmed_has_stock",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False
    )
    verification_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    verification_version: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    features_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    stock_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    generated_by: Mapped[str] = mapped_column(Text, nullable=False)  # 'gemini' for now
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_by: Mapped[str | None] = mapped_column(Text, nullable=True)  # until auth exists
    # {model, prompt_version, rejected_features, notes}; written once with the version
    generation_json: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
