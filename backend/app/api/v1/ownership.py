"""
Who may touch what: the one ownership check, used by every endpoint.

own_resources is a dependency of the /api/v1 router, after the login guard: any path with
{drawing_id}, {shop_code} or {project_id} is checked here, so a new endpoint under either is protected
without doing anything. Extractions, verifications, part models and process plans all hang
off a drawing, so they follow its owner.

A shop code can also arrive in a query or a body; those endpoints ask UserShops. A project
id in a query or a form is checked by the endpoint with require_own_project.

Someone else's drawing, shop or project answers exactly like one that does not exist (404), so an id
can't be used to find out what other people have. One with no owner belongs to nobody.
"""

import uuid

from fastapi import Depends, Request
from sqlalchemy import select

from app.api.v1.auth import require_user
from app.core.errors import AppError
from app.db.tooling_tables import shops
from app.services.auth.service import Sessions, get_auth_sessions
from app.services.drawing_repository import DrawingRepository, get_drawing_repository
from app.services.project_repository import ProjectRepository, get_project_repository
from app.services.shop.common import ensure_user_shop, get_tooling_sessions


async def require_own_drawing(
    drawings: DrawingRepository, drawing_id: uuid.UUID, user_id: uuid.UUID
):
    """The drawing, if it is this user's; else 404 DRAWING_NOT_FOUND."""
    drawing = await drawings.get(drawing_id)
    if drawing is None or drawing.owner_id != user_id:
        raise AppError(404, "DRAWING_NOT_FOUND", f"Drawing {drawing_id} does not exist",
                       {"drawing_id": str(drawing_id)})
    return drawing


async def require_own_project(
    projects: ProjectRepository, project_id: uuid.UUID, user_id: uuid.UUID
):
    """The project, if it is this user's; else 404 PROJECT_NOT_FOUND."""
    project = await projects.get(project_id)
    if project is None or project.owner_id != user_id:
        raise AppError(404, "PROJECT_NOT_FOUND", f"Project {project_id} does not exist",
                       {"project_id": str(project_id)})
    return project


async def require_own_shop(tooling: Sessions, shop_code: str, user_id: uuid.UUID) -> None:
    """404 SHOP_NOT_FOUND unless this shop is this user's."""
    async with tooling() as session:
        owner = await session.scalar(select(shops.c.owner_id).where(shops.c.shop_code == shop_code))
    if owner != user_id:  # also: no such shop, and a shop nobody owns
        raise AppError(404, "SHOP_NOT_FOUND", f"Shop {shop_code} does not exist",
                       {"shop_code": shop_code})


class UserShops:
    """The logged-in user's shop, for endpoints that are not under /shops/{shop_code}."""

    def __init__(self, request: Request, auth: Sessions, tooling: Sessions) -> None:
        self._request, self._auth, self._tooling = request, auth, tooling

    async def mine(self) -> str:
        user = await require_user(self._request, self._auth)
        async with self._tooling() as session, session.begin():
            return await ensure_user_shop(session, user.id)

    async def require(self, shop_code: str) -> str:
        """`shop_code` if it is the user's, else 404."""
        user = await require_user(self._request, self._auth)
        await require_own_shop(self._tooling, shop_code, user.id)
        return shop_code


def get_user_shops(
    request: Request,
    auth: Sessions = Depends(get_auth_sessions),
    tooling: Sessions = Depends(get_tooling_sessions),
) -> UserShops:
    return UserShops(request, auth, tooling)


async def own_resources(
    request: Request,
    sessions: Sessions = Depends(get_auth_sessions),
    drawings: DrawingRepository = Depends(get_drawing_repository),
    tooling: Sessions = Depends(get_tooling_sessions),
    projects: ProjectRepository = Depends(get_project_repository),
) -> None:
    raw_project = request.path_params.get("project_id")
    if raw_project is not None:
        user = await require_user(request, sessions)
        try:
            project_id = uuid.UUID(raw_project)
        except ValueError:
            return  # the endpoint's own validation answers 422
        await require_own_project(projects, project_id, user.id)
    shop_code = request.path_params.get("shop_code")
    if shop_code is not None:
        user = await require_user(request, sessions)
        await require_own_shop(tooling, shop_code, user.id)
    raw = request.path_params.get("drawing_id")
    if raw is None:
        return
    user = await require_user(request, sessions)
    try:
        drawing_id = uuid.UUID(raw)
    except ValueError:
        return  # not an id at all: the endpoint's own validation answers 422
    await require_own_drawing(drawings, drawing_id, user.id)
