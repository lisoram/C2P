"""
Module 4: saved process plans (migration 0008) and their names (migration 0013).

status lifecycle (one row per version, 1, 2, ... per drawing, never reused):
    draft  ->  approved   (final: a trigger refuses any update or delete)
    draft  ->  discarded  (final; the row stays so the version number is never reused)
At most one draft per drawing. Editing an approved version creates the next version as a
draft (based_on_version). shop_code has no foreign key; see the migration for why.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

PLAN_STATUSES = ("draft", "approved", "discarded")
PLAN_NAME_MAX = 60  # the column size (migration 0013)


class ProcessPlan(Base):
    __tablename__ = "process_plans"
    __table_args__ = (
        UniqueConstraint("drawing_id", "version", name="uq_process_plans_drawing_version"),
        CheckConstraint("version >= 1", name="ck_process_plans_version"),
        CheckConstraint(
            "status IN ('draft', 'approved', 'discarded')", name="ck_process_plans_status"
        ),
        CheckConstraint(
            "(status = 'approved') = (approved_at IS NOT NULL AND approval_json IS NOT NULL)",
            name="ck_process_plans_approved",
        ),
        CheckConstraint(
            "(status = 'discarded') = (discarded_at IS NOT NULL)",
            name="ck_process_plans_discarded",
        ),
        CheckConstraint(
            "based_on_version IS NULL OR based_on_version < version",
            name="ck_process_plans_based_on",
        ),
        Index(
            "uq_process_plans_one_draft",
            "drawing_id",
            unique=True,
            postgresql_where=text("status = 'draft'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    based_on_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    part_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("part_models.id", ondelete="CASCADE"), nullable=False
    )
    part_model_version: Mapped[int] = mapped_column(Integer, nullable=False)
    shop_code: Mapped[str] = mapped_column(Text, nullable=False)
    availability_as_of: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    planned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    generated_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    plan_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    edit_log: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_by: Mapped[str | None] = mapped_column(Text, nullable=True)  # until auth exists
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    discarded_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ProcessPlanName(Base):
    """The name a user gave a plan version. Kept apart from the plan, so that naming an
    approved or discarded version never writes its row."""

    __tablename__ = "process_plan_names"
    __table_args__ = (CheckConstraint("btrim(name) <> ''", name="ck_process_plan_names_not_blank"),)

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("process_plans.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(PLAN_NAME_MAX), nullable=False)
