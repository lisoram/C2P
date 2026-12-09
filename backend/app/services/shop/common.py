"""Pieces shared by the Module 3 services: the session source and shop lookup."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import AsyncSessionLocal
from app.core.errors import AppError
from app.db.tooling_tables import shops

Sessions = async_sessionmaker[AsyncSession]


def get_tooling_sessions() -> Sessions:
    """FastAPI dependency. Tests override it to point at a temporary seeded database."""
    return AsyncSessionLocal


async def resolve_shop_code(session: AsyncSession, shop_code: str | None) -> str:
    """The given shop (404 SHOP_NOT_FOUND if unknown), or the default shop when None."""
    if shop_code is None:
        found = await session.scalar(select(shops.c.shop_code).where(shops.c.is_default))
        if found is None:
            raise AppError(404, "SHOP_NOT_FOUND", "No default shop exists (is the seed loaded?)",
                           {"shop_code": None})
        return found
    found = await session.scalar(select(shops.c.shop_code).where(shops.c.shop_code == shop_code))
    if found is None:
        raise AppError(404, "SHOP_NOT_FOUND", f"Shop {shop_code} does not exist",
                       {"shop_code": shop_code})
    return found
