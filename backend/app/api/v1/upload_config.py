"""GET /api/v1/upload-config: what an upload form needs to know before uploading."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings
from app.services.extraction.file_types import ACCEPTED_EXTENSIONS

router = APIRouter(tags=["drawings"])


class UploadConfigOut(BaseModel):
    max_upload_mb: int
    accepted_extensions: list[str]


@router.get("/upload-config", response_model=UploadConfigOut,
            summary="Accepted file types and size limit")
async def upload_config() -> UploadConfigOut:
    return UploadConfigOut(max_upload_mb=settings.MAX_UPLOAD_MB,
                           accepted_extensions=list(ACCEPTED_EXTENSIONS))
