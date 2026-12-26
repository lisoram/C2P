"""
Who may touch what: the one ownership check, used by every endpoint.

own_resources is a dependency of the /api/v1 router, after the login guard: any path with
{drawing_id} is checked here, so a new endpoint under a drawing is protected without doing
anything. Extractions, verifications, part models and process plans all hang off a
drawing, so they follow its owner.

Someone else's drawing answers exactly like one that does not exist (404), so an id can't
be used to find out what other people have. A drawing with no owner belongs to nobody.
"""

import uuid

from fastapi import Depends, Request

from app.api.v1.auth import require_user
from app.core.errors import AppError
from app.services.auth.service import Sessions, get_auth_sessions
from app.services.drawing_repository import DrawingRepository, get_drawing_repository


async def require_own_drawing(
    drawings: DrawingRepository, drawing_id: uuid.UUID, user_id: uuid.UUID
):
    """The drawing, if it is this user's; else 404 DRAWING_NOT_FOUND."""
    drawing = await drawings.get(drawing_id)
    if drawing is None or drawing.owner_id != user_id:
        raise AppError(404, "DRAWING_NOT_FOUND", f"Drawing {drawing_id} does not exist",
                       {"drawing_id": str(drawing_id)})
    return drawing


async def own_resources(
    request: Request,
    sessions: Sessions = Depends(get_auth_sessions),
    drawings: DrawingRepository = Depends(get_drawing_repository),
) -> None:
    raw = request.path_params.get("drawing_id")
    if raw is None:
        return
    user = await require_user(request, sessions)
    try:
        drawing_id = uuid.UUID(raw)
    except ValueError:
        return  # not an id at all: the endpoint's own validation answers 422
    await require_own_drawing(drawings, drawing_id, user.id)
