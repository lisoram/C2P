"""
Module 3, Step 1: what a shop owns (tools and machines), plus the summary, warnings
and change log.

Every write runs in ONE transaction together with its inventory_events rows (R10).
Rows being changed are locked (SELECT ... FOR UPDATE), so two people editing the
shared DEV-SHARED shop can't break "free <= owned" halfway; otherwise the last write
wins (accepted for the dev stage). Bulk writes and kits are all-or-nothing (R9).
"""

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Table, and_, delete, func, select, union_all, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.timeutils import now_ist
from app.db.tooling_tables import (
    inventory_events,
    machine_types,
    machines,
    shop_inventory_warnings,
    shop_machines,
    shop_tool_inventory,
    shops,
    starter_kit_machines,
    starter_kit_tools,
    starter_kits,
    tool_types,
    tools,
)
from app.schemas.shop import (
    ApplyKitResult,
    BulkItem,
    BulkResult,
    CustomMachineRequest,
    InventoryEvent,
    LastUpdate,
    OwnedMachine,
    OwnedMachineWrite,
    OwnedTool,
    OwnedToolPage,
    OwnedToolWrite,
    ShopOut,
    ShopSummary,
    ShopWarning,
)
from app.services.shop import rules
from app.services.shop.catalog import _clean, _escape_like
from app.services.shop.common import Sessions, resolve_shop_code

logger = get_logger(__name__)

USER_SOURCE_ID = "USER-ENTERED"


@dataclass(frozen=True)
class Kind:
    """What differs between owned tools and owned machines."""

    name: Literal["tool", "machine"]
    table: Table
    code: str  # column name of the item code
    catalogue: Table
    not_found: str  # error code when the code is not in the catalogue
    fields: tuple[str, ...]  # free-text fields a PUT may set


TOOL = Kind("tool", shop_tool_inventory, "tool_code", tools, "TOOL_NOT_FOUND", ("location", "note"))
MACHINE = Kind("machine", shop_machines, "machine_code", machines, "MACHINE_NOT_FOUND", ("note",))


@dataclass
class WriteOutcome:
    status: Literal["added", "updated", "unchanged"]
    clamped: bool = False


def _counts(row) -> rules.Counts:
    return rules.Counts(row["qty_owned"], row["qty_available"], row["unavailable_reason"])


def _slug(text: str) -> str:
    return (re.sub(r"[^A-Z0-9]+", "-", text.upper()).strip("-") or "MACHINE")[:30].rstrip("-")


class InventoryService:
    def __init__(self, sessions: Sessions) -> None:
        self.sessions = sessions

    # ── the one write path ───────────────────────────────────────────────────
    @staticmethod
    async def _event(
        session: AsyncSession,
        *,
        shop: str,
        kind: Kind,
        code: str,
        action: str,
        old: dict | None,
        new: dict | None,
        author: str,
        now: datetime,
    ) -> None:
        await session.execute(
            inventory_events.insert().values(
                event_id=uuid.uuid4(),
                shop_code=shop,
                item_kind=kind.name,
                item_code=code,
                action=action,
                old_value=old,
                new_value=new,
                changed_by=author,
                changed_at=now,
            )
        )

    async def _lock(self, session: AsyncSession, kind: Kind, shop: str, code: str):
        return (
            (
                await session.execute(
                    select(kind.table)
                    .where(kind.table.c.shop_code == shop, kind.table.c[kind.code] == code)
                    .with_for_update()
                )
            )
            .mappings()
            .first()
        )

    async def _set_owned(
        self,
        session: AsyncSession,
        kind: Kind,
        shop: str,
        code: str,
        qty_owned: int,
        *,
        author: str,
        now: datetime,
        fields: dict[str, Any] | None = None,
        new_action: str = "added",
        change_action: str = "qty_owned_changed",
        event_extra: dict[str, Any] | None = None,
        only_raise: bool = False,
    ) -> WriteOutcome:
        """Set one owned count (R1-R3, R6, R7) and log it (R10). Caller holds the transaction.

        only_raise (kits, R8): never lower an existing count; decided under the row lock.
        """
        fields = fields or {}
        extra = event_extra or {}
        current = await self._lock(session, kind, shop, code)
        if current is None:
            counts = rules.newly_owned(qty_owned)  # R1
            inserted = await session.execute(
                pg_insert(kind.table)
                .values(
                    shop_code=shop,
                    **{kind.code: code},
                    qty_owned=counts.qty_owned,
                    qty_available=counts.qty_available,
                    unavailable_reason=None,
                    availability_updated_at=now,
                    availability_updated_by=author,
                    created_at=now,
                    updated_at=now,
                    **fields,
                )
                .on_conflict_do_nothing()
                .returning(kind.table.c.shop_code)
            )
            if inserted.first() is not None:
                await self._event(
                    session,
                    shop=shop,
                    kind=kind,
                    code=code,
                    action=new_action,
                    old=None,
                    new={
                        "qty_owned": counts.qty_owned,
                        "qty_available": counts.qty_available,
                        **{k: v for k, v in fields.items() if v is not None},
                        **extra,
                    },
                    author=author,
                    now=now,
                )
                return WriteOutcome("added")
            current = await self._lock(session, kind, shop, code)  # added meanwhile by someone else

        if only_raise and current["qty_owned"] >= qty_owned:
            return WriteOutcome("unchanged")
        counts = rules.owned_changed(_counts(current), qty_owned)  # R2, R3, R6
        values: dict[str, Any] = {}
        if counts.qty_owned != current["qty_owned"]:
            values["qty_owned"] = counts.qty_owned
        availability_changed = (
            counts.qty_available != current["qty_available"]
            or counts.unavailable_reason != current["unavailable_reason"]
        )
        if availability_changed:  # R7
            values.update(
                qty_available=counts.qty_available,
                unavailable_reason=counts.unavailable_reason,
                availability_updated_at=now,
                availability_updated_by=author,
            )
        changed_fields = {k: v for k, v in fields.items() if current[k] != v}
        values.update(changed_fields)
        if not values:
            return WriteOutcome("unchanged")
        await session.execute(
            update(kind.table)
            .where(kind.table.c.shop_code == shop, kind.table.c[kind.code] == code)
            .values(**values, updated_at=now)
        )
        old = {
            "qty_owned": current["qty_owned"],
            "qty_available": current["qty_available"],
            "unavailable_reason": current["unavailable_reason"],
            **{k: current[k] for k in changed_fields},
        }
        new = {
            "qty_owned": counts.qty_owned,
            "qty_available": counts.qty_available,
            "unavailable_reason": counts.unavailable_reason,
            **changed_fields,
            **extra,
        }
        if counts.clamped:
            new["clamped"] = True
        await self._event(
            session,
            shop=shop,
            kind=kind,
            code=code,
            action=change_action,
            old=old,
            new=new,
            author=author,
            now=now,
        )
        return WriteOutcome("updated", counts.clamped)

    async def _require_in_catalogue(self, session: AsyncSession, kind: Kind, code: str) -> None:
        found = await session.scalar(
            select(kind.catalogue.c[kind.code]).where(kind.catalogue.c[kind.code] == code)
        )
        if found is None:
            raise AppError(
                404,
                kind.not_found,
                f"{kind.name.capitalize()} {code} is not in the catalogue",
                {kind.code: code},
            )

    # ── shops ────────────────────────────────────────────────────────────────
    async def list_shops(self) -> list[ShopOut]:
        async with self.sessions() as session:
            rows = (
                (
                    await session.execute(
                        select(shops).order_by(shops.c.is_default.desc(), shops.c.shop_code)
                    )
                )
                .mappings()
                .all()
            )
        return [ShopOut(**r) for r in rows]

    async def default_shop(self) -> ShopOut:
        async with self.sessions() as session:
            code = await resolve_shop_code(session, None)
            row = (
                (await session.execute(select(shops).where(shops.c.shop_code == code)))
                .mappings()
                .one()
            )
        return ShopOut(**row)

    async def summary(self, shop_code: str) -> ShopSummary:
        async with self.sessions() as session:
            shop = await resolve_shop_code(session, shop_code)
            t = (
                (
                    await session.execute(
                        select(
                            func.count(func.distinct(tools.c.tool_type)).label("types"),
                            func.coalesce(func.sum(shop_tool_inventory.c.qty_owned), 0).label(
                                "owned"
                            ),
                            func.coalesce(func.sum(shop_tool_inventory.c.qty_available), 0).label(
                                "free"
                            ),
                        )
                        .join(tools, tools.c.tool_code == shop_tool_inventory.c.tool_code)
                        .where(shop_tool_inventory.c.shop_code == shop)
                    )
                )
                .mappings()
                .one()
            )
            m = (
                (
                    await session.execute(
                        select(
                            func.coalesce(func.sum(shop_machines.c.qty_owned), 0).label("owned"),
                            func.coalesce(func.sum(shop_machines.c.qty_available), 0).label("free"),
                        ).where(shop_machines.c.shop_code == shop)
                    )
                )
                .mappings()
                .one()
            )
            warnings = await session.scalar(
                select(func.count())
                .select_from(shop_inventory_warnings)
                .where(shop_inventory_warnings.c.shop_code == shop)
            )
            updates = union_all(
                select(
                    shop_tool_inventory.c.availability_updated_at.label("at"),
                    shop_tool_inventory.c.availability_updated_by.label("by"),
                ).where(shop_tool_inventory.c.shop_code == shop),
                select(
                    shop_machines.c.availability_updated_at, shop_machines.c.availability_updated_by
                ).where(shop_machines.c.shop_code == shop),
            ).subquery()
            last = (
                (
                    await session.execute(
                        select(updates.c.at, updates.c.by).order_by(updates.c.at.desc()).limit(1)
                    )
                )
                .mappings()
                .first()
            )
        return ShopSummary(
            shop_code=shop,
            tool_types_owned=t["types"],
            tools_owned_qty=t["owned"],
            tools_available_qty=t["free"],
            machines_owned=m["owned"],
            machines_available=m["free"],
            warnings_count=warnings or 0,
            last_availability_update=LastUpdate(at=last["at"], by=last["by"]) if last else None,
        )

    # ── owned tools ──────────────────────────────────────────────────────────
    @staticmethod
    def _owned_tools_query(shop: str):
        return (
            select(
                shop_tool_inventory,
                tools.c.name,
                tools.c.tool_type,
                tool_types.c.category,
                tools.c.origin,
                tools.c.vendor,
                tools.c.dc_mm,
                tools.c.thread_designation,
                tools.c.insert_interface,
            )
            .join(tools, tools.c.tool_code == shop_tool_inventory.c.tool_code)
            .join(tool_types, tool_types.c.tool_type == tools.c.tool_type)
            .where(shop_tool_inventory.c.shop_code == shop)
        )

    async def _owned_tool(self, session: AsyncSession, shop: str, code: str) -> OwnedTool:
        row = (
            (
                await session.execute(
                    self._owned_tools_query(shop).where(shop_tool_inventory.c.tool_code == code)
                )
            )
            .mappings()
            .one()
        )
        return OwnedTool(**_clean(dict(row)))

    async def owned_tools(
        self,
        shop_code: str,
        *,
        category: str | None,
        tool_type: str | None,
        q: str | None,
        only_available: bool,
        page: int,
        page_size: int,
    ) -> OwnedToolPage:
        async with self.sessions() as session:
            shop = await resolve_shop_code(session, shop_code)
            query = self._owned_tools_query(shop)
            if category:
                query = query.where(tool_types.c.category == category)
            if tool_type:
                query = query.where(tools.c.tool_type == tool_type)
            if q and q.strip():
                pattern = f"%{_escape_like(q.strip())}%"
                query = query.where(
                    tools.c.tool_code.ilike(pattern, escape="\\")
                    | tools.c.name.ilike(pattern, escape="\\")
                )
            if only_available:
                query = query.where(shop_tool_inventory.c.qty_available > 0)
            total = await session.scalar(select(func.count()).select_from(query.subquery()))
            rows = (
                (
                    await session.execute(
                        query.order_by(
                            tool_types.c.category,
                            tools.c.tool_type,
                            tools.c.dc_mm.asc().nulls_last(),
                            tools.c.tool_code,
                        )
                        .limit(page_size)
                        .offset((page - 1) * page_size)
                    )
                )
                .mappings()
                .all()
            )
        return OwnedToolPage(
            items=[OwnedTool(**_clean(dict(r))) for r in rows],
            total=total or 0,
            page=page,
            page_size=page_size,
        )

    async def put_tool(
        self, shop_code: str, tool_code: str, qty_owned: int, fields: dict[str, Any], author: str
    ) -> OwnedToolWrite:
        rules.check_owned(qty_owned)  # R4
        now = now_ist()
        async with self.sessions() as session, session.begin():
            shop = await resolve_shop_code(session, shop_code)
            await self._require_in_catalogue(session, TOOL, tool_code)
            outcome = await self._set_owned(
                session, TOOL, shop, tool_code, qty_owned, fields=fields, author=author, now=now
            )
            row = await self._owned_tool(session, shop, tool_code)
        self._log_write("tool", shop, tool_code, outcome, author)
        return OwnedToolWrite(**row.model_dump(), clamped=outcome.clamped)

    async def remove(self, kind: Kind, shop_code: str, code: str, author: str) -> None:
        now = now_ist()
        async with self.sessions() as session, session.begin():
            shop = await resolve_shop_code(session, shop_code)
            current = await self._lock(session, kind, shop, code)
            if current is None:
                raise AppError(
                    404,
                    "NOT_OWNED",
                    f"{shop} does not own {kind.name} {code}",
                    {"shop_code": shop, kind.code: code},
                )
            await session.execute(
                delete(kind.table).where(
                    kind.table.c.shop_code == shop, kind.table.c[kind.code] == code
                )
            )
            old = {
                "qty_owned": current["qty_owned"],
                "qty_available": current["qty_available"],
                "unavailable_reason": current["unavailable_reason"],
                **{k: current[k] for k in kind.fields if current[k] is not None},
            }
            await self._event(
                session,
                shop=shop,
                kind=kind,
                code=code,
                action="removed",
                old=old,
                new=None,
                author=author,
                now=now,
            )
        logger.info(
            "Shop item removed",
            extra={
                "shop_code": shop,
                "item_kind": kind.name,
                "item_code": code,
                "changed_by": author,
            },
        )

    async def bulk_tools(self, shop_code: str, items: list[BulkItem], author: str) -> BulkResult:
        """R9: every item is checked first; one invalid item means nothing is written."""
        codes = [i.tool_code for i in items]
        duplicates = sorted({c for c in codes if codes.count(c) > 1})
        bad_qty = [
            {"tool_code": i.tool_code, "qty_owned": i.qty_owned}
            for i in items
            if not 1 <= i.qty_owned <= rules.MAX_QTY
        ]
        now = now_ist()
        async with self.sessions() as session, session.begin():
            shop = await resolve_shop_code(session, shop_code)
            known = set(
                (
                    await session.scalars(
                        select(tools.c.tool_code).where(tools.c.tool_code.in_(sorted(set(codes))))
                    )
                ).all()
            )
            unknown = sorted(set(codes) - known)
            if unknown or bad_qty or duplicates:
                details = {
                    "unknown_codes": unknown,
                    "invalid_qty": bad_qty,
                    "duplicate_codes": duplicates,
                }
                if unknown:
                    raise AppError(
                        422,
                        "UNKNOWN_CODES",
                        f"{len(unknown)} tool code(s) are not in the catalogue; nothing was saved",
                        details,
                    )
                if bad_qty:
                    raise AppError(
                        422,
                        "INVALID_QTY",
                        f"{len(bad_qty)} item(s) have qty_owned outside 1..{rules.MAX_QTY}; "
                        "nothing was saved",
                        details,
                    )
                raise AppError(
                    422,
                    "DUPLICATE_CODES",
                    "Each tool may appear only once in a bulk request; nothing was saved",
                    details,
                )
            added = updated = 0
            for item in sorted(items, key=lambda i: i.tool_code):  # fixed lock order
                outcome = await self._set_owned(
                    session, TOOL, shop, item.tool_code, item.qty_owned, author=author, now=now
                )
                added += outcome.status == "added"
                updated += outcome.status == "updated"
        logger.info(
            "Shop bulk add",
            extra={"shop_code": shop, "added": added, "updated": updated, "changed_by": author},
        )
        return BulkResult(added=added, updated=updated)

    async def apply_kit(self, shop_code: str, kit_code: str, author: str) -> ApplyKitResult:
        """R8: owned = max(existing, kit qty); a second application changes nothing."""
        now = now_ist()
        result = {"tools_added": 0, "tools_updated": 0, "machines_added": 0, "machines_updated": 0}
        async with self.sessions() as session, session.begin():
            shop = await resolve_shop_code(session, shop_code)
            if (
                await session.scalar(
                    select(starter_kits.c.kit_code).where(starter_kits.c.kit_code == kit_code)
                )
                is None
            ):
                raise AppError(
                    404,
                    "KIT_NOT_FOUND",
                    f"Starter kit {kit_code} does not exist",
                    {"kit_code": kit_code},
                )
            for kind, kit_table, label in (
                (TOOL, starter_kit_tools, "tools"),
                (MACHINE, starter_kit_machines, "machines"),
            ):
                owned = kind.table.c.qty_owned
                rows = (
                    await session.execute(
                        select(kit_table.c[kind.code], kit_table.c.qty, owned)
                        .outerjoin(
                            kind.table,
                            and_(
                                kind.table.c[kind.code] == kit_table.c[kind.code],
                                kind.table.c.shop_code == shop,
                            ),
                        )
                        .where(kit_table.c.kit_code == kit_code)
                        .order_by(kit_table.c[kind.code])
                    )
                ).all()
                for code, kit_qty, existing in rows:
                    target = rules.kit_target(existing, kit_qty)
                    if target is None:
                        continue
                    outcome = await self._set_owned(
                        session,
                        kind,
                        shop,
                        code,
                        target,
                        author=author,
                        now=now,
                        new_action="kit_applied",
                        change_action="kit_applied",
                        event_extra={"kit_code": kit_code},
                        only_raise=True,
                    )
                    if outcome.status != "unchanged":
                        result[f"{label}_{outcome.status}"] += 1
        logger.info(
            "Starter kit applied",
            extra={"shop_code": shop, "kit_code": kit_code, **result, "changed_by": author},
        )
        return ApplyKitResult(**result)

    # ── owned machines ───────────────────────────────────────────────────────
    @staticmethod
    def _owned_machines_query(shop: str):
        return (
            select(
                shop_machines,
                machines.c.machine_type,
                machine_types.c.name.label("machine_type_name"),
                machine_types.c.machine_kind,
                machines.c.origin,
                machines.c.make,
                machines.c.model,
            )
            .join(machines, machines.c.machine_code == shop_machines.c.machine_code)
            .join(machine_types, machine_types.c.machine_type == machines.c.machine_type)
            .where(shop_machines.c.shop_code == shop)
        )

    async def owned_machines(self, shop_code: str) -> list[OwnedMachine]:
        async with self.sessions() as session:
            shop = await resolve_shop_code(session, shop_code)
            rows = (
                (
                    await session.execute(
                        self._owned_machines_query(shop).order_by(
                            machine_types.c.machine_kind,
                            machines.c.machine_type,
                            shop_machines.c.machine_code,
                        )
                    )
                )
                .mappings()
                .all()
            )
        return [OwnedMachine(**r) for r in rows]

    async def _owned_machine(self, session: AsyncSession, shop: str, code: str) -> OwnedMachine:
        row = (
            (
                await session.execute(
                    self._owned_machines_query(shop).where(shop_machines.c.machine_code == code)
                )
            )
            .mappings()
            .one()
        )
        return OwnedMachine(**row)

    async def put_machine(
        self, shop_code: str, machine_code: str, qty_owned: int, fields: dict[str, Any], author: str
    ) -> OwnedMachineWrite:
        rules.check_owned(qty_owned)  # R4
        now = now_ist()
        async with self.sessions() as session, session.begin():
            shop = await resolve_shop_code(session, shop_code)
            await self._require_in_catalogue(session, MACHINE, machine_code)
            outcome = await self._set_owned(
                session,
                MACHINE,
                shop,
                machine_code,
                qty_owned,
                fields=fields,
                author=author,
                now=now,
            )
            row = await self._owned_machine(session, shop, machine_code)
        self._log_write("machine", shop, machine_code, outcome, author)
        return OwnedMachineWrite(**row.model_dump(), clamped=outcome.clamped)

    async def add_custom_machine(
        self, shop_code: str, request: CustomMachineRequest
    ) -> OwnedMachineWrite:
        """A machine that isn't in the catalogue: origin 'user_entered', specs unverified."""
        rules.check_owned(request.qty_owned)
        now = now_ist()
        author = request.author
        async with self.sessions() as session, session.begin():
            shop = await resolve_shop_code(session, shop_code)
            allowed = list(
                (
                    await session.scalars(
                        select(machine_types.c.machine_type).order_by(machine_types.c.machine_type)
                    )
                ).all()
            )
            if request.machine_type not in allowed:
                raise AppError(
                    422,
                    "UNKNOWN_MACHINE_TYPE",
                    f"Unknown machine type {request.machine_type}",
                    {"machine_type": request.machine_type, "allowed": allowed},
                )
            code = f"USR-{_slug(request.model)}-{uuid.uuid4().hex[:6].upper()}"
            await session.execute(
                machines.insert().values(
                    machine_code=code,
                    machine_type=request.machine_type,
                    origin="user_entered",
                    make=request.make,
                    model=request.model,
                    is_generic_profile=False,
                    source_id=USER_SOURCE_ID,
                    **request.specs.model_dump(exclude_none=True),
                )
            )
            await self._set_owned(
                session,
                MACHINE,
                shop,
                code,
                request.qty_owned,
                author=author,
                now=now,
                event_extra={"custom": True, "model": request.model},
            )
            row = await self._owned_machine(session, shop, code)
        logger.info(
            "Custom machine added",
            extra={"shop_code": shop, "machine_code": code, "changed_by": author},
        )
        return OwnedMachineWrite(**row.model_dump())

    # ── warnings and history ─────────────────────────────────────────────────
    async def warnings(self, shop_code: str) -> list[ShopWarning]:
        async with self.sessions() as session:
            shop = await resolve_shop_code(session, shop_code)
            rows = (
                (
                    await session.execute(
                        select(
                            shop_inventory_warnings.c.warning,
                            shop_inventory_warnings.c.tool_code,
                            shop_inventory_warnings.c.name,
                            shop_inventory_warnings.c.message,
                        )
                        .where(shop_inventory_warnings.c.shop_code == shop)
                        .order_by(
                            shop_inventory_warnings.c.warning, shop_inventory_warnings.c.tool_code
                        )
                    )
                )
                .mappings()
                .all()
            )
        return [ShopWarning(**r) for r in rows]

    async def events(self, shop_code: str, limit: int) -> list[InventoryEvent]:
        async with self.sessions() as session:
            shop = await resolve_shop_code(session, shop_code)
            rows = (
                (
                    await session.execute(
                        select(inventory_events)
                        .where(inventory_events.c.shop_code == shop)
                        .order_by(
                            inventory_events.c.changed_at.desc(),
                            inventory_events.c.item_kind,
                            inventory_events.c.item_code,
                        )
                        .limit(limit)
                    )
                )
                .mappings()
                .all()
            )
        return [InventoryEvent(**r) for r in rows]

    @staticmethod
    def _log_write(kind: str, shop: str, code: str, outcome: WriteOutcome, author: str) -> None:
        logger.info(
            "Shop item written",
            extra={
                "shop_code": shop,
                "item_kind": kind,
                "item_code": code,
                "result": outcome.status,
                "clamped": outcome.clamped,
                "changed_by": author,
            },
        )
