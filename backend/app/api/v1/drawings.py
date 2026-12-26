"""
/api/v1/drawings: upload a drawing and read its extraction.

GET  /drawings                    the user's own drawings, newest first; ?project_id= one project's
POST /drawings                    multipart upload -> 202, extraction runs in background;
                                  form field project_id says which project
GET  /drawings/{id}               metadata + status
GET  /drawings/{id}/extraction    200 only when an extraction exists, otherwise:
                                  404 DRAWING_NOT_FOUND | 409 EXTRACTION_NOT_READY |
                                  409 EXTRACTION_FAILED

A drawing belongs to whoever uploaded it; ownership.py hides it from everyone else.
"""

import uuid
from pathlib import PurePath

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile, status

from app.api.v1.auth import require_user
from app.api.v1.errors import error_responses
from app.api.v1.ownership import require_own_project
from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.models.user import User
from app.schemas.drawing import DrawingOut, ExtractionOut
from app.services.drawing_repository import DrawingRepository, get_drawing_repository
from app.services.extraction.file_types import ACCEPTED_EXTENSIONS, detect_file_type
from app.services.extraction.service import expire_if_stale, run_extraction
from app.services.project_repository import ProjectRepository, get_project_repository
from app.services.storage import FileStorage, get_file_storage

router = APIRouter(prefix="/drawings", tags=["drawings"])
logger = get_logger(__name__)


async def _get_drawing_or_404(drawing_id: uuid.UUID, repo: DrawingRepository):
    drawing = await repo.get(drawing_id)
    if drawing is None:
        raise AppError(404, "DRAWING_NOT_FOUND", f"Drawing {drawing_id} does not exist",
                       {"drawing_id": str(drawing_id)})
    return await expire_if_stale(drawing, repo)


@router.get("", response_model=list[DrawingOut], responses=error_responses(404),
            summary="Your drawings, newest first")
async def list_drawings(
    project_id: uuid.UUID | None = None,
    repo: DrawingRepository = Depends(get_drawing_repository),
    projects: ProjectRepository = Depends(get_project_repository),
    user: User = Depends(require_user),
) -> list[DrawingOut]:
    if project_id is not None:
        await require_own_project(projects, project_id, user.id)
    return [DrawingOut.from_orm_drawing(await expire_if_stale(d, repo))
            for d in await repo.list_owned(user.id, project_id)]


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=DrawingOut,
             responses=error_responses(400, 404, 413), summary="Upload a drawing and start extraction")
async def upload_drawing(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    project_id: uuid.UUID | None = Form(None),
    projects: ProjectRepository = Depends(get_project_repository),
    repo: DrawingRepository = Depends(get_drawing_repository),
    storage: FileStorage = Depends(get_file_storage),
    user: User = Depends(require_user),
) -> DrawingOut:
    if project_id is not None:  # before anything is stored
        await require_own_project(projects, project_id, user.id)
    file_name = PurePath(file.filename or "").name
    info = detect_file_type(file_name)
    if info is None:
        raise AppError(400, "UNSUPPORTED_FILE_TYPE",
                       f"File type of '{file_name}' is not supported",
                       {"file_name": file_name, "accepted": list(ACCEPTED_EXTENSIONS)})

    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(413, "FILE_TOO_LARGE",
                       f"File exceeds the {settings.MAX_UPLOAD_MB} MB limit",
                       {"max_mb": settings.MAX_UPLOAD_MB})
    if not data:
        raise AppError(400, "EMPTY_FILE", "The uploaded file is empty", {"file_name": file_name})

    mongo_file_id = await storage.save(file_name, data, file.content_type)
    try:
        drawing = await repo.create(file_name=file_name, file_type=info.file_type,
                                    mongo_file_id=mongo_file_id, owner_id=user.id,
                                    project_id=project_id)
    except Exception:
        await storage.delete(mongo_file_id)  # don't leave an orphan file in GridFS
        raise

    background_tasks.add_task(run_extraction, drawing.id)
    logger.info("Drawing uploaded", extra={"drawing_id": str(drawing.id),
                                           "file_type": info.file_type, "bytes": len(data)})
    return DrawingOut.from_orm_drawing(drawing)


@router.get("/{drawing_id}", response_model=DrawingOut, responses=error_responses(404),
            summary="Drawing metadata and status")
async def get_drawing(
    drawing_id: uuid.UUID,
    repo: DrawingRepository = Depends(get_drawing_repository),
) -> DrawingOut:
    return DrawingOut.from_orm_drawing(await _get_drawing_or_404(drawing_id, repo))


@router.get("/{drawing_id}/extraction", response_model=ExtractionOut,
            responses=error_responses(404, 409),
            summary="Raw extraction result (200 only when it exists)")
async def get_extraction(
    drawing_id: uuid.UUID,
    repo: DrawingRepository = Depends(get_drawing_repository),
) -> ExtractionOut:
    drawing = await _get_drawing_or_404(drawing_id, repo)

    if drawing.status == "uploaded":
        raise AppError(409, "EXTRACTION_NOT_READY", "Extraction is still running",
                       {"status": "uploaded"})
    if drawing.status == "failed":
        raise AppError(409, "EXTRACTION_FAILED", "Extraction failed for this drawing",
                       {"status": "failed", "error_code": drawing.error_code,
                        "error_detail": drawing.error_detail})

    extraction = await repo.get_latest_extraction(drawing_id)
    if extraction is None:  # 'extracted' without a row should never happen; don't 200 on it
        raise AppError(409, "EXTRACTION_NOT_READY", "No extraction stored for this drawing",
                       {"status": drawing.status})
    return ExtractionOut(
        extraction_id=extraction.id, drawing_id=drawing_id,
        extracted_at=extraction.extracted_at,
        raw_json=extraction.raw_json, checks_json=extraction.checks_json,
    )
