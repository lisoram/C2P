"""
The shop check: before planning, the user confirms their shop's tools and machines are right for
the drawing's NEWEST part model version (table shop_checks, one row per part model).

A screen rule (the step lock), like the rest of it: creating a plan does not ask for a check.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.errors import AppError
from app.models.part_model import PartModel
from app.models.shop_check import ShopCheck
from app.schemas.shop_check import ShopCheckOut
from app.services.part_model.repository import Sessions
from app.services.shop.inventory import InventoryService


def _out(model: PartModel | None, check: ShopCheck | None) -> ShopCheckOut:
    return ShopCheckOut(
        checked=check is not None,
        part_model_version=model.version if model else None,
        checked_at=check.checked_at if check else None,
        checked_by=check.checked_by if check else None,
    )


class ShopCheckService:
    def __init__(self, sessions: Sessions) -> None:
        self.sessions = sessions

    async def _latest(self, session, drawing_id: uuid.UUID) -> tuple[PartModel | None, ShopCheck | None]:
        model = await session.scalar(
            select(PartModel)
            .where(PartModel.drawing_id == drawing_id)
            .order_by(PartModel.version.desc())
            .limit(1)
        )
        check = await session.get(ShopCheck, model.id) if model else None
        return model, check

    async def get(self, drawing_id: uuid.UUID) -> ShopCheckOut:
        """The check of the newest part model; with no part model, not checked (no error)."""
        async with self.sessions() as session:
            return _out(*await self._latest(session, drawing_id))

    async def check(
        self, drawing_id: uuid.UUID, version: int, user_name: str, shop_code: str, inventory: InventoryService
    ) -> ShopCheckOut:
        """Saves the check for `version`, which must be the newest part model and confirmed, with
        the user's shop holding a tool and a machine. Pressed twice, or two requests at once:
        one row, the first check is returned unchanged."""
        async with self.sessions() as session:
            model, check = await self._latest(session, drawing_id)
            if model is None:
                raise AppError(404, "PART_MODEL_NOT_FOUND", "The drawing has no part model yet.",
                               {"drawing_id": str(drawing_id)})
            if model.version != version:
                raise AppError(
                    409,
                    "PART_MODEL_NOT_LATEST",
                    f"Part model v{version} is not the newest; v{model.version} is. Check the shop for it.",
                    {"drawing_id": str(drawing_id), "latest_version": model.version},
                )
            if model.status != "confirmed":
                raise AppError(
                    409,
                    "PART_MODEL_NOT_CONFIRMED",
                    "The drawing's part model is not confirmed; confirm it before checking the shop.",
                    {"drawing_id": str(drawing_id), "latest_version": model.version},
                )
            if check is not None:
                return _out(model, check)
            summary = await inventory.summary(shop_code)
            if summary.tool_types_owned < 1 or summary.machines_owned < 1:
                raise AppError(
                    409,
                    "SHOP_EMPTY",
                    "Add at least one tool and one machine to your shop first.",
                    {"shop_code": shop_code, "tool_types_owned": summary.tool_types_owned,
                     "machines_owned": summary.machines_owned},
                )
            await session.execute(
                pg_insert(ShopCheck)
                .values(part_model_id=model.id, checked_at=datetime.now(UTC), checked_by=user_name)
                .on_conflict_do_nothing(index_elements=[ShopCheck.part_model_id])
            )
            await session.commit()
            check = await session.get(ShopCheck, model.id, populate_existing=True)
            return _out(model, check)
