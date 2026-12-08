"""
Module 2: the human verification of one drawing's extraction.

status lifecycle:
    pending <-> blocked_missing_fields  ->  confirmed  --reopen-->  pending / blocked ...
                                                       <--discard--

`verified_json` is the working draft until confirmed, the final data after.
Every confirm also stores an unchangeable snapshot in verification_versions
(version 1, 2, ...); `confirmed_version` is the latest. While a verified drawing
is reopened for editing, that latest version stays the valid data.
extractions.raw_json is never modified.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

VERIFICATION_STATUSES = ("pending", "blocked_missing_fields", "confirmed")


class Verification(Base):
    __tablename__ = "verifications"
    __table_args__ = (
        UniqueConstraint("drawing_id", name="uq_verifications_drawing_id"),
        CheckConstraint(
            "status IN ('pending', 'blocked_missing_fields', 'confirmed')",
            name="ck_verifications_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    drawing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False
    )
    extraction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("extractions.id", ondelete="CASCADE"), nullable=False
    )
    verified_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(Text, nullable=False)
    confirmed_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verified_by: Mapped[str | None] = mapped_column(Text, nullable=True)  # until auth exists
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class VerificationVersion(Base):
    """A confirmed snapshot. Written once by confirm, never changed."""

    __tablename__ = "verification_versions"
    __table_args__ = (
        UniqueConstraint("verification_id", "version", name="uq_verification_versions_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    verification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("verifications.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    verified_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    verified_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
