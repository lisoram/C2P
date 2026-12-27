"""
The read-only tooling catalogue (Module 3, Phase A): tool categories, tool search
and detail, machine types and machines, starter kits. Nothing here writes.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.tooling_tables import (
    data_sources,
    machine_type_operations,
    machine_types,
    machines,
    operation_tool_types,
    operation_types,
    shop_tool_inventory,
    starter_kit_machines,
    starter_kit_tools,
    starter_kits,
    tool_material_suitability,
    tool_types,
    tools,
)
from app.schemas.catalog import (
    MachineOut,
    MachineTypeOperation,
    MachineTypeOut,
    SourceRef,
    StarterKitDetail,
    StarterKitMachine,
    StarterKitSummary,
    StarterKitTool,
    ToolCategory,
    ToolDetail,
    ToolOperation,
    ToolPage,
    ToolPartner,
    ToolSummary,
    ToolTypeSummary,
)
from app.services.shop.common import Sessions, resolve_shop_code, visible_machines

# Category order and labels for the browser (the values of tool_types.category)
CATEGORY_LABELS = {
    "holemaking": "Hole making",
    "threading": "Threading",
    "milling": "Milling",
    "turning": "Turning",
    "grooving_parting": "Grooving & parting",
    "boring": "Boring",
    "insert": "Inserts",
    "holding": "Holders & tool holding",
}
USABLE_RATINGS = ("first_choice", "good_choice")
MAX_PARTNERS = 50

OriginFilter = Literal["generic_standard", "vendor", "all"]


@dataclass(frozen=True)
class ToolFilters:
    category: str | None = None
    tool_type: str | None = None
    origin: OriginFilter = "generic_standard"
    dc_min: float | None = None
    dc_max: float | None = None
    thread: str | None = None
    iso_group: str | None = None
    q: str | None = None


def _clean(row: dict[str, Any]) -> dict[str, Any]:
    """Decimal -> float, so responses carry JSON numbers."""
    return {k: float(v) if isinstance(v, Decimal) else v for k, v in row.items()}


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class CatalogService:
    def __init__(self, sessions: Sessions) -> None:
        self.sessions = sessions

    # ── tools ───────────────────────────────────────────────────────────────
    async def tool_categories(self) -> list[ToolCategory]:
        counts = (
            select(tools.c.tool_type,
                   func.count().filter(tools.c.origin == "generic_standard").label("count_generic"),
                   func.count().filter(tools.c.origin == "vendor").label("count_vendor"))
            .where(tools.c.is_active)
            .group_by(tools.c.tool_type)
            .subquery())
        query = (
            select(tool_types.c.category, tool_types.c.tool_type, tool_types.c.name,
                   tool_types.c.is_insert, tool_types.c.is_holder, tool_types.c.machine_kind,
                   func.coalesce(counts.c.count_generic, 0).label("count_generic"),
                   func.coalesce(counts.c.count_vendor, 0).label("count_vendor"))
            .outerjoin(counts, counts.c.tool_type == tool_types.c.tool_type)
            .order_by(tool_types.c.name))
        async with self.sessions() as session:
            rows = (await session.execute(query)).mappings().all()
        grouped: dict[str, list[ToolTypeSummary]] = {c: [] for c in CATEGORY_LABELS}
        for row in rows:
            grouped.setdefault(row["category"], []).append(
                ToolTypeSummary(**{k: row[k] for k in ToolTypeSummary.model_fields}))
        return [ToolCategory(category=c, label=CATEGORY_LABELS.get(c, c), tool_types=types)
                for c, types in grouped.items() if types]

    @staticmethod
    def _suitability(codes) -> Any:
        """{tool_code: {P: rating, ...}} for the given tools, as a subquery."""
        return (
            select(tool_material_suitability.c.tool_code,
                   func.jsonb_object_agg(tool_material_suitability.c.iso_group,
                                         tool_material_suitability.c.rating).label("suitability"))
            .where(tool_material_suitability.c.tool_code.in_(codes))
            .group_by(tool_material_suitability.c.tool_code)
            .subquery())

    async def search_tools(self, filters: ToolFilters, shop_code: str | None,
                           page: int, page_size: int) -> ToolPage:
        conditions = [tools.c.is_active]
        if filters.origin != "all":
            conditions.append(tools.c.origin == filters.origin)
        if filters.category:
            conditions.append(tool_types.c.category == filters.category)
        if filters.tool_type:
            conditions.append(tools.c.tool_type == filters.tool_type)
        if filters.dc_min is not None:
            conditions.append(tools.c.dc_mm >= filters.dc_min)
        if filters.dc_max is not None:
            conditions.append(tools.c.dc_mm <= filters.dc_max)
        if filters.thread:
            conditions.append(func.upper(tools.c.thread_designation) == filters.thread.strip().upper())
        if filters.iso_group:
            conditions.append(
                select(literal(1)).where(
                    tool_material_suitability.c.tool_code == tools.c.tool_code,
                    tool_material_suitability.c.iso_group == filters.iso_group,
                    tool_material_suitability.c.rating.in_(USABLE_RATINGS),
                ).exists())
        if filters.q and filters.q.strip():
            pattern = f"%{_escape_like(filters.q.strip())}%"
            conditions.append(or_(tools.c.tool_code.ilike(pattern, escape="\\"),
                                  tools.c.name.ilike(pattern, escape="\\"),
                                  tools.c.vendor_ordering_code.ilike(pattern, escape="\\")))
        base = (select(tools.c.tool_code)
                .join(tool_types, tool_types.c.tool_type == tools.c.tool_type)
                .where(and_(*conditions)))

        async with self.sessions() as session:
            shop = await resolve_shop_code(session, shop_code)
            total = await session.scalar(select(func.count()).select_from(base.subquery()))
            page_codes = (
                base.order_by(tools.c.tool_type, tools.c.dc_mm.asc().nulls_last(), tools.c.tool_code)
                .limit(page_size).offset((page - 1) * page_size)
                .subquery())
            suitability = self._suitability(select(page_codes.c.tool_code))
            query = (
                select(tools.c.tool_code, tools.c.name, tools.c.tool_type, tool_types.c.category,
                       tools.c.origin, tools.c.vendor, tools.c.dc_mm, tools.c.thread_designation,
                       tools.c.insert_iso_code, tools.c.insert_interface, tools.c.substrate_code,
                       suitability.c.suitability,
                       func.coalesce(shop_tool_inventory.c.qty_owned, 0).label("owned_qty"))
                .join(page_codes, page_codes.c.tool_code == tools.c.tool_code)
                .join(tool_types, tool_types.c.tool_type == tools.c.tool_type)
                .outerjoin(suitability, suitability.c.tool_code == tools.c.tool_code)
                .outerjoin(shop_tool_inventory,
                           and_(shop_tool_inventory.c.tool_code == tools.c.tool_code,
                                shop_tool_inventory.c.shop_code == shop))
                .order_by(tools.c.tool_type, tools.c.dc_mm.asc().nulls_last(), tools.c.tool_code))
            rows = (await session.execute(query)).mappings().all()
        items = [ToolSummary(**{**_clean(dict(r)), "suitability": r["suitability"] or {}})
                 for r in rows]
        return ToolPage(items=items, total=total or 0, page=page, page_size=page_size)

    async def tool_detail(self, tool_code: str) -> ToolDetail:
        async with self.sessions() as session:
            row = (await session.execute(
                select(tools, tool_types.c.name.label("tool_type_name"), tool_types.c.category,
                       tool_types.c.is_insert, tool_types.c.is_holder, tool_types.c.machine_kind,
                       data_sources.c.title.label("source_title"),
                       data_sources.c.publisher.label("source_publisher"),
                       data_sources.c.url.label("source_url"))
                .join(tool_types, tool_types.c.tool_type == tools.c.tool_type)
                .join(data_sources, data_sources.c.source_id == tools.c.source_id)
                .where(tools.c.tool_code == tool_code))).mappings().first()
            if row is None:
                raise AppError(404, "TOOL_NOT_FOUND", f"Tool {tool_code} is not in the catalogue",
                               {"tool_code": tool_code})
            suitability = dict((await session.execute(
                select(tool_material_suitability.c.iso_group, tool_material_suitability.c.rating)
                .where(tool_material_suitability.c.tool_code == tool_code))).all())
            operations = (await session.execute(
                select(operation_tool_types.c.operation, operation_types.c.name,
                       operation_tool_types.c.preference)
                .join(operation_types,
                      operation_types.c.operation == operation_tool_types.c.operation)
                .where(operation_tool_types.c.tool_type == row["tool_type"])
                .order_by(operation_tool_types.c.preference, operation_tool_types.c.operation)
            )).mappings().all()
            partners = await self._partners(session, row)
        data = _clean(dict(row))
        return ToolDetail(
            **{k: v for k, v in data.items() if k in ToolDetail.model_fields},
            suitability=suitability,
            operations=[ToolOperation(**o) for o in operations],
            compatible_partners=partners,
            source=SourceRef(source_id=row["source_id"], title=row["source_title"],
                             publisher=row["source_publisher"], url=row["source_url"],
                             page=row["source_page"]),
        )

    @staticmethod
    async def _partners(session: AsyncSession, row) -> list[ToolPartner]:
        """Holders for an insert, inserts for a holder: same insert_interface."""
        if not row["insert_interface"] or not (row["is_insert"] or row["is_holder"]):
            return []
        wanted = tool_types.c.is_holder if row["is_insert"] else tool_types.c.is_insert
        found = (await session.execute(
            select(tools.c.tool_code, tools.c.name, tools.c.tool_type, tools.c.origin)
            .join(tool_types, tool_types.c.tool_type == tools.c.tool_type)
            .where(tools.c.insert_interface == row["insert_interface"], wanted, tools.c.is_active,
                   tools.c.tool_code != row["tool_code"])
            .order_by(case((tools.c.origin == "generic_standard", 0), else_=1), tools.c.tool_code)
            .limit(MAX_PARTNERS))).mappings().all()
        return [ToolPartner(**p) for p in found]

    # ── machines ────────────────────────────────────────────────────────────
    async def machine_types(self) -> list[MachineTypeOut]:
        async with self.sessions() as session:
            types = (await session.execute(
                select(machine_types).order_by(machine_types.c.machine_type))).mappings().all()
            ops = (await session.execute(
                select(machine_type_operations.c.machine_type, operation_types.c.operation,
                       operation_types.c.name)
                .join(operation_types,
                      operation_types.c.operation == machine_type_operations.c.operation)
                .order_by(operation_types.c.operation))).mappings().all()
        by_type: dict[str, list[MachineTypeOperation]] = {}
        for op in ops:
            by_type.setdefault(op["machine_type"], []).append(
                MachineTypeOperation(operation=op["operation"], name=op["name"]))
        return [MachineTypeOut(**t, operations=by_type.get(t["machine_type"], [])) for t in types]

    async def machines(self, machine_type: str | None, shop_code: str) -> list[MachineOut]:
        query = (select(machines, machine_types.c.name.label("machine_type_name"),
                        machine_types.c.machine_kind)
                 .join(machine_types, machine_types.c.machine_type == machines.c.machine_type)
                 .where(visible_machines(shop_code))
                 .order_by(machines.c.origin, machines.c.machine_type, machines.c.machine_code))
        if machine_type:
            query = query.where(machines.c.machine_type == machine_type)
        async with self.sessions() as session:
            rows = (await session.execute(query)).mappings().all()
        return [MachineOut(**_clean(dict(r))) for r in rows]

    # ── starter kits ────────────────────────────────────────────────────────
    @staticmethod
    def _kit_summary_query():
        tool_counts = (select(func.count()).where(starter_kit_tools.c.kit_code == starter_kits.c.kit_code)
                       .scalar_subquery())
        machine_counts = (select(func.count())
                          .where(starter_kit_machines.c.kit_code == starter_kits.c.kit_code)
                          .scalar_subquery())
        return select(starter_kits.c.kit_code, starter_kits.c.name, starter_kits.c.description,
                      tool_counts.label("tool_count"), machine_counts.label("machine_count"))

    async def starter_kits(self) -> list[StarterKitSummary]:
        async with self.sessions() as session:
            rows = (await session.execute(
                self._kit_summary_query().order_by(starter_kits.c.kit_code))).mappings().all()
        return [StarterKitSummary(**r) for r in rows]

    async def starter_kit(self, kit_code: str) -> StarterKitDetail:
        async with self.sessions() as session:
            kit = (await session.execute(
                self._kit_summary_query().where(starter_kits.c.kit_code == kit_code))).mappings().first()
            if kit is None:
                raise AppError(404, "KIT_NOT_FOUND", f"Starter kit {kit_code} does not exist",
                               {"kit_code": kit_code})
            kit_tools = (await session.execute(
                select(tools.c.tool_code, tools.c.name, tools.c.tool_type, tool_types.c.category,
                       starter_kit_tools.c.qty)
                .join(tools, tools.c.tool_code == starter_kit_tools.c.tool_code)
                .join(tool_types, tool_types.c.tool_type == tools.c.tool_type)
                .where(starter_kit_tools.c.kit_code == kit_code)
                .order_by(tool_types.c.category, tools.c.tool_type, tools.c.dc_mm.asc().nulls_last(),
                          tools.c.tool_code))).mappings().all()
            kit_machines = (await session.execute(
                select(machines.c.machine_code, machines.c.machine_type, machines.c.make,
                       machines.c.model, starter_kit_machines.c.qty)
                .join(machines, machines.c.machine_code == starter_kit_machines.c.machine_code)
                .where(starter_kit_machines.c.kit_code == kit_code)
                .order_by(machines.c.machine_code))).mappings().all()
        return StarterKitDetail(**kit, tools=[StarterKitTool(**t) for t in kit_tools],
                                machines=[StarterKitMachine(**m) for m in kit_machines])
