"""
/api/v1/drawings/{id}/shop-check: the user checked their shop for the drawing's newest part
model before planning (the step lock's Shop setup step; a screen rule, planning does not ask).

GET   .../shop-check   { checked, part_model_version, checked_at, checked_by } for the newest
                       part model (no part model: checked false and nulls)
POST  .../shop-check   { part_model_version }: save the check (idempotent). 409 when that version
                       is not the newest, not confirmed, or the user's shop has no tool or machine.

{drawing_id} in the path: ownership.py checks the drawing. The shop is the user's own and
checked_by is the user's name; neither comes from the request.
"""

import uuid

from fastapi import APIRouter, Depends

from app.api.v1.auth import require_user
from app.api.v1.errors import error_responses
from app.api.v1.ownership import UserShops, get_user_shops
from app.models.user import User
from app.schemas.shop_check import ShopCheckOut, ShopCheckRequest
from app.services.part_model.repository import Sessions, get_part_model_sessions
from app.services.shop.common import get_tooling_sessions
from app.services.shop.inventory import InventoryService
from app.services.shop_check import ShopCheckService

router = APIRouter(prefix="/drawings/{drawing_id}/shop-check", tags=["shop-check"])


def get_shop_check_service(sessions: Sessions = Depends(get_part_model_sessions)) -> ShopCheckService:
    return ShopCheckService(sessions)


@router.get(
    "",
    response_model=ShopCheckOut,
    responses=error_responses(404),
    summary="Whether the shop was checked for the newest part model",
)
async def get_shop_check(
    drawing_id: uuid.UUID,
    service: ShopCheckService = Depends(get_shop_check_service),
) -> ShopCheckOut:
    return await service.get(drawing_id)


@router.post(
    "",
    response_model=ShopCheckOut,
    responses=error_responses(404, 409),
    summary="Save that the shop was checked for the newest part model (idempotent)",
)
async def save_shop_check(
    drawing_id: uuid.UUID,
    request: ShopCheckRequest,
    service: ShopCheckService = Depends(get_shop_check_service),
    user: User = Depends(require_user),
    mine: UserShops = Depends(get_user_shops),
    tooling: Sessions = Depends(get_tooling_sessions),
) -> ShopCheckOut:
    shop = await mine.mine()
    return await service.check(drawing_id, request.part_model_version, user.name, shop, InventoryService(tooling))
