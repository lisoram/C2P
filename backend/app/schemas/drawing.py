"""Request/response models for /api/v1/drawings. Timestamps are returned in IST."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel

from app.core.timeutils import ISTDatetime


class DrawingOut(BaseModel):
    drawing_id: uuid.UUID
    file_name: str
    file_type: str
    mongo_file_id: str
    project_id: uuid.UUID | None = None
    status: Literal["uploaded", "extracted", "failed", "verified"]
    error_code: str | None = None
    error_detail: str | None = None
    created_at: ISTDatetime
    extracted_at: ISTDatetime | None = None

    @classmethod
    def from_orm_drawing(cls, d) -> "DrawingOut":
        return cls(
            drawing_id=d.id, file_name=d.file_name, file_type=d.file_type,
            mongo_file_id=d.mongo_file_id, project_id=d.project_id, status=d.status, error_code=d.error_code,
            error_detail=d.error_detail, created_at=d.created_at, extracted_at=d.extracted_at,
        )


class ExtractionOut(BaseModel):
    extraction_id: uuid.UUID
    drawing_id: uuid.UUID
    extracted_at: ISTDatetime
    raw_json: dict[str, Any]
    checks_json: dict[str, Any]
