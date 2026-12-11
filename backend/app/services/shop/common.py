"""Pieces shared by the Module 3 services: the session source, shop lookup, the write
transaction and the one lock order."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import AsyncSessionLocal
from app.core.errors import AppError
from app.core.logging import get_logger
from app.db.tooling_tables import shops

logger = get_logger(__name__)

Sessions = async_sessionmaker[AsyncSession]

# Postgres errors that mean "another writer got in the way"; the transaction was rolled back
CONFLICT_SQLSTATES = {
    "40P01": "deadlock_detected",
    "40001": "serialization_failure",
    "55P03": "lock_not_available",
}
CONCURRENT_UPDATE_MESSAGE = (
    "Someone changed the same items at the same moment. Nothing was saved - please try again."
)


def lock_order(column: ColumnElement) -> ColumnElement:
    """THE order rows are locked in, everywhere: byte order (COLLATE "C"), which is also
    Python's str order, so `sorted(codes)` in Python and ORDER BY lock_order(code) in SQL
    agree. The database's own collation (en_US.utf8) sorts some codes differently, and two
    writers locking the same rows in different orders can deadlock. Tools are always
    locked before machines."""
    return column.collate("C")


@asynccontextmanager
async def write_transaction(sessions: Sessions) -> AsyncIterator[AsyncSession]:
    """One Module 3 write: everything in it commits together or not at all (R10). If
    Postgres aborts it because of another writer (deadlock, lock conflict), the caller
    gets 409 CONCURRENT_UPDATE; nothing was saved and nothing is retried."""
    try:
        async with sessions() as session, session.begin():
            yield session
    except DBAPIError as exc:
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate not in CONFLICT_SQLSTATES:
            raise
        logger.warning(
            "Concurrent update rejected",
            extra={"sqlstate": sqlstate, "reason": CONFLICT_SQLSTATES[sqlstate]},
        )
        raise AppError(409, "CONCURRENT_UPDATE", CONCURRENT_UPDATE_MESSAGE) from exc


def get_tooling_sessions() -> Sessions:
    """FastAPI dependency. Tests override it to point at a temporary seeded database."""
    return AsyncSessionLocal


async def resolve_shop_code(session: AsyncSession, shop_code: str | None) -> str:
    """The given shop (404 SHOP_NOT_FOUND if unknown), or the default shop when None."""
    if shop_code is None:
        found = await session.scalar(select(shops.c.shop_code).where(shops.c.is_default))
        if found is None:
            raise AppError(
                404,
                "SHOP_NOT_FOUND",
                "No default shop exists (is the seed loaded?)",
                {"shop_code": None},
            )
        return found
    found = await session.scalar(select(shops.c.shop_code).where(shops.c.shop_code == shop_code))
    if found is None:
        raise AppError(
            404, "SHOP_NOT_FOUND", f"Shop {shop_code} does not exist", {"shop_code": shop_code}
        )
    return found
