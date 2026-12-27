"""
/api/v1/drawings/{id}/preview: pictures of the uploaded file (services/preview.py).

GET /drawings/{id}/preview                  what there is to show: kind and page sizes
GET /drawings/{id}/preview/pages/{page}     one page as a picture; page counts from 1
      ?x&y&w&h   PDF only: the region to draw, as fractions of the page from the top left
      ?width     PDF only: how many pixels wide to draw it

ownership.py hides another user's drawing from both. Nothing is cached by the browser.
"""

import asyncio
import uuid

from fastapi import APIRouter, Depends, Query, Response
from gridfs.errors import NoFile

from app.api.v1.errors import error_responses
from app.core.errors import AppError
from app.schemas.preview import PreviewOut, PreviewPage
from app.services import preview
from app.services.drawing_repository import DrawingRepository, get_drawing_repository
from app.services.storage import FileStorage, get_file_storage

router = APIRouter(prefix="/drawings", tags=["drawings"])

NO_STORE = {"Cache-Control": "no-store"}
PICTURE_HEADERS = {
    **NO_STORE,
    "X-Content-Type-Options": "nosniff",  # believe our Content-Type, don't guess
    "Content-Security-Policy": "default-src 'none'; sandbox",  # nothing in it may run
    "Cross-Origin-Resource-Policy": "same-site",
}


async def _get_drawing(drawing_id: uuid.UUID, repo: DrawingRepository):
    drawing = await repo.get(drawing_id)
    if drawing is None:
        raise AppError(404, "DRAWING_NOT_FOUND", f"Drawing {drawing_id} does not exist",
                       {"drawing_id": str(drawing_id)})
    return drawing


async def _read(storage: FileStorage, file_id: str) -> bytes:
    try:
        return await storage.read(file_id)
    except NoFile as exc:
        raise AppError(409, "PREVIEW_UNAVAILABLE", "The stored file is missing") from exc


@router.get("/{drawing_id}/preview", response_model=PreviewOut,
            responses=error_responses(404, 409), summary="What can be shown of the uploaded file")
async def get_preview(
    drawing_id: uuid.UUID,
    response: Response,
    repo: DrawingRepository = Depends(get_drawing_repository),
    storage: FileStorage = Depends(get_file_storage),
) -> PreviewOut:
    drawing = await _get_drawing(drawing_id, repo)
    response.headers.update(NO_STORE)
    if drawing.file_type not in preview.PREVIEWABLE:  # DWG, DXF, DWT, STEP
        return PreviewOut(kind="none", file_type=drawing.file_type, pages=[])
    data = await _read(storage, drawing.mongo_file_id)
    kind, sizes = await asyncio.to_thread(preview.describe, data)
    return PreviewOut(kind=kind, file_type=drawing.file_type,
                      pages=[PreviewPage(width=w, height=h) for w, h in sizes])


@router.get(
    "/{drawing_id}/preview/pages/{page}",
    response_class=Response,
    responses={
        200: {"content": {"image/png": {}, "image/jpeg": {}}, "description": "The page"},
        **error_responses(404, 409),
    },
    summary="One page of the uploaded file as a picture",
)
async def get_preview_page(
    drawing_id: uuid.UUID,
    page: int,
    x: float = Query(0.0, ge=0, le=1 - preview.MIN_REGION),
    y: float = Query(0.0, ge=0, le=1 - preview.MIN_REGION),
    w: float = Query(1.0, ge=preview.MIN_REGION, le=1),
    h: float = Query(1.0, ge=preview.MIN_REGION, le=1),
    width: int = Query(1600, ge=50, le=preview.MAX_SIDE_PX),
    repo: DrawingRepository = Depends(get_drawing_repository),
    storage: FileStorage = Depends(get_file_storage),
) -> Response:
    drawing = await _get_drawing(drawing_id, repo)
    if drawing.file_type not in preview.PREVIEWABLE:
        raise AppError(409, "PREVIEW_UNAVAILABLE",
                       f"There is no preview for {drawing.file_type.upper()} files")
    data = await _read(storage, drawing.mongo_file_id)
    content, media_type = await asyncio.to_thread(
        preview.picture, data, page, preview.Region(x, y, w, h), width)
    name = f"page-{page}.{media_type.split('/')[1]}"  # ours: the uploaded name stays out
    return Response(content=content, media_type=media_type, headers={
        **PICTURE_HEADERS, "Content-Disposition": f'inline; filename="{name}"'})
