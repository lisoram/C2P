"""
ORM models for Module 1: drawings and their extractions.

drawings.status lifecycle:  uploaded -> extracted | failed;  extracted -> verified (Module 2)
On failure, error_code + error_detail say why (e.g. DWG_CONVERSION_FAILED,
CAD_PARSE_FAILED, EXTRACTION_FAILED, INTERRUPTED). The raw file stays in GridFS.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.project import Project
from app.models.user import User

DRAWING_STATUSES = ("uploaded", "extracted", "failed", "verified")


class Drawing(Base):
    __tablename__ = "drawings"
    __table_args__ = (
        Index("ix_drawings_owner_created", "owner_id", "created_at"),
        Index("ix_drawings_project_created", "project_id", "created_at"),
        # in a project of the same owner, or (no owner) in none
        ForeignKeyConstraint(
            ["project_id", "owner_id"], [Project.id, Project.owner_id],
            name="fk_drawings_project_owner",
        ),
        CheckConstraint(
            "(project_id IS NULL) = (owner_id IS NULL)", name="ck_drawings_project_with_owner"
        ),
        CheckConstraint(
            "status IN ('uploaded', 'extracted', 'failed', 'verified')", name="ck_drawings_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_type: Mapped[str] = mapped_column(Text, nullable=False)  # jpeg|png|pdf|dwg|dxf|dwt|step
    mongo_file_id: Mapped[str] = mapped_column(Text, nullable=False)  # GridFS ObjectId as string
    # who uploaded it; None only for drawings from before per-user data (migration 0011)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(User.id), nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="uploaded")
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )


class Extraction(Base):
    __tablename__ = "extractions"
    __table_args__ = (Index("ix_extractions_drawing_id", "drawing_id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("drawings.id", ondelete="CASCADE"),
        nullable=False,
    )
    raw_json: Mapped[dict] = mapped_column(JSONB, nullable=False)  # Gemini output (nulls dropped)
    checks_json: Mapped[dict] = mapped_column(JSONB, nullable=False)  # code checks, rules_version
    extracted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
