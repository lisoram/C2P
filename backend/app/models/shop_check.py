"""
shop_checks: the user checked their shop (tools and machines) for one part model version
before planning (migration 0015). One row per part model; a new part model version needs a
new check, changing tools afterwards does not cancel one.

A separate table, not columns on part_models: a confirmed part model row is final (trigger
part_models_confirmed_is_final, migration 0006). A screen rule only: planning does not ask.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ShopCheck(Base):
    __tablename__ = "shop_checks"

    part_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("part_models.id", ondelete="CASCADE"), primary_key=True
    )
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    checked_by: Mapped[str] = mapped_column(Text, nullable=False)
