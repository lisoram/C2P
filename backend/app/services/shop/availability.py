"""
Module 3, Step 2: how many of each owned tool / machine are free right now.

A PATCH is all-or-nothing (R9): every row is checked under a row lock first, and one bad
row means nothing is written; the error lists every bad row. Only rows whose free count
or reason actually changes are written, stamped and logged (R7, R10).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.timeutils import now_ist
from app.schemas.shop import AvailabilityPatch, AvailabilityResult
from app.services.shop import rules
from app.services.shop.common import Sessions, lock_order, resolve_shop_code, write_transaction
from app.services.shop.inventory import MACHINE, TOOL, Kind, counts_of, record_event

logger = get_logger(__name__)


@dataclass(frozen=True)
class Requested:
    kind: Kind
    code: str
    qty_available: int
    reason: str | None


def _describe(counts: rules.Counts) -> dict[str, Any]:
    return {
        "qty_owned": counts.qty_owned,
        "qty_available": counts.qty_available,
        "unavailable_reason": counts.unavailable_reason,
    }


class AvailabilityService:
    def __init__(self, sessions: Sessions) -> None:
        self.sessions = sessions

    async def _write(
        self,
        session: AsyncSession,
        kind: Kind,
        shop: str,
        row,
        after: rules.Counts,
        *,
        author: str,
        now: datetime,
    ) -> bool:
        """Save one row's free count and reason if they changed (R7) and log it (R10)."""
        before = counts_of(row)
        if not rules.availability_changed(before, after):
            return False
        code = row[kind.code]
        await session.execute(
            update(kind.table)
            .where(kind.table.c.shop_code == shop, kind.table.c[kind.code] == code)
            .values(
                qty_available=after.qty_available,
                unavailable_reason=after.unavailable_reason,
                availability_updated_at=now,
                availability_updated_by=author,
                updated_at=now,
            )
        )
        await record_event(
            session,
            shop=shop,
            kind=kind,
            code=code,
            action="availability_changed",
            old=_describe(before),
            new=_describe(after),
            author=author,
            now=now,
        )
        return True

    async def patch(self, shop_code: str, request: AvailabilityPatch) -> AvailabilityResult:
        wanted = [
            Requested(TOOL, t.tool_code, t.qty_available, t.unavailable_reason)
            for t in request.tools
        ] + [
            Requested(MACHINE, m.machine_code, m.qty_available, m.unavailable_reason)
            for m in request.machines
        ]
        seen: set[tuple[str, str]] = set()
        duplicates = []
        for item in wanted:
            key = (item.kind.name, item.code)
            if key in seen:
                duplicates.append({"item_kind": item.kind.name, "code": item.code})
            seen.add(key)

        author = request.author
        now = now_ist()
        changed = {"tool": 0, "machine": 0}
        async with write_transaction(self.sessions) as session:
            shop = await resolve_shop_code(session, shop_code)
            if duplicates:
                raise AppError(
                    422,
                    "DUPLICATE_CODES",
                    "Each item may appear only once in a request; nothing was saved",
                    {"duplicate_codes": duplicates},
                )
            # lock every requested row, tools then machines, each in code order
            owned: dict[tuple[str, str], Any] = {}
            for kind in (TOOL, MACHINE):
                codes = sorted({i.code for i in wanted if i.kind is kind})
                if not codes:
                    continue
                rows = await session.execute(
                    select(kind.table)
                    .where(kind.table.c.shop_code == shop, kind.table.c[kind.code].in_(codes))
                    .order_by(lock_order(kind.table.c[kind.code]))
                    .with_for_update()
                )
                for row in rows.mappings():
                    owned[(kind.name, row[kind.code])] = row

            not_owned = [
                {"item_kind": i.kind.name, "code": i.code}
                for i in wanted
                if (i.kind.name, i.code) not in owned
            ]
            out_of_range = [
                {
                    "item_kind": i.kind.name,
                    "code": i.code,
                    "qty_available": i.qty_available,
                    "qty_owned": owned[(i.kind.name, i.code)]["qty_owned"],
                }
                for i in wanted
                if (i.kind.name, i.code) in owned
                and not rules.available_in_range(
                    i.qty_available, owned[(i.kind.name, i.code)]["qty_owned"]
                )
            ]
            details = {"not_owned": not_owned, "out_of_range": out_of_range}
            if not_owned:
                raise AppError(
                    404,
                    "NOT_OWNED",
                    f"{shop} does not own {len(not_owned)} of the items; nothing was saved",
                    details,
                )
            if out_of_range:  # R5
                raise AppError(
                    422,
                    "QTY_AVAILABLE_OUT_OF_RANGE",
                    f"{len(out_of_range)} item(s) have qty_available outside 0..qty_owned; "
                    "nothing was saved",
                    details,
                )

            for item in sorted(wanted, key=lambda i: (i.kind.name, i.code)):
                row = owned[(item.kind.name, item.code)]
                after = rules.availability_set(counts_of(row), item.qty_available, item.reason)
                if await self._write(session, item.kind, shop, row, after, author=author, now=now):
                    changed[item.kind.name] += 1
        return self._result(shop, changed, author, now, "Availability updated")

    async def reset(self, shop_code: str, author: str) -> AvailabilityResult:
        """'Everything is free': free = owned and no reason, on every row that differs."""
        now = now_ist()
        changed = {"tool": 0, "machine": 0}
        async with write_transaction(self.sessions) as session:
            shop = await resolve_shop_code(session, shop_code)
            for kind in (TOOL, MACHINE):
                table = kind.table
                rows = await session.execute(
                    select(table)
                    .where(
                        table.c.shop_code == shop,
                        or_(
                            table.c.qty_available < table.c.qty_owned,
                            table.c.unavailable_reason.is_not(None),
                        ),
                    )
                    .order_by(lock_order(table.c[kind.code]))
                    .with_for_update()
                )
                for row in rows.mappings().all():
                    after = rules.availability_set(counts_of(row), row["qty_owned"], None)
                    if await self._write(session, kind, shop, row, after, author=author, now=now):
                        changed[kind.name] += 1
        return self._result(shop, changed, author, now, "Availability reset")

    @staticmethod
    def _result(
        shop: str, changed: dict[str, int], author: str, now: datetime, message: str
    ) -> AvailabilityResult:
        logger.info(
            message,
            extra={
                "shop_code": shop,
                "tools_changed": changed["tool"],
                "machines_changed": changed["machine"],
                "changed_by": author,
            },
        )
        return AvailabilityResult(
            tools_changed=changed["tool"],
            machines_changed=changed["machine"],
            updated_at=now if any(changed.values()) else None,
        )
