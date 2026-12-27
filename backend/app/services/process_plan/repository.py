"""
Module 4: database reads for the process plan (Phases A to C), and the saved plans (Phase D).

The tooling tables are read with plain SQL (as Module 2.5 reads `materials`): they are
defined by app/db/sql/001_tooling_reference.sql, not by SQLAlchemy models, and Module 3's
app/db/tooling_tables.py is left unchanged. Part models are read through Module 2.5's ORM
model; only confirmed rows are used (a confirmed row never changes).
"""

import json
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import AsyncSessionLocal
from app.models.part_model import PartModel
from app.services.process_plan.chat import Capability, ToolAttrs
from app.services.process_plan.rulebook import (
    FastenerHole,
    MaterialGroup,
    MetricThread,
    OperationToolType,
    OperationType,
    ReamAllowance,
    Rule,
    RuleBook,
    RuleStep,
)
from app.services.process_plan.tooling import PartnerQuery, ToolQuery, ToolRow

Sessions = async_sessionmaker[AsyncSession]


def get_process_plan_sessions() -> Sessions:
    """FastAPI dependency (later phases). Tests point it at a temporary database."""
    return AsyncSessionLocal


def _float(value: Decimal | float | None) -> float | None:
    return None if value is None else float(value)


def _json(value: dict | str) -> dict:
    return json.loads(value) if isinstance(value, str) else value


class ProcessPlanRepository:
    def __init__(self, sessions: Sessions) -> None:
        self.sessions = sessions

    async def rulebook(self) -> RuleBook:
        async with self.sessions() as session:
            rules = await session.execute(
                text(
                    "SELECT rule_id, feature_type, priority, conditions, description "
                    "FROM feature_operation_rules"
                )
            )
            steps = await session.execute(
                text(
                    "SELECT rule_id, seq, operation, preferred_tool_type, size_rule, size_param, "
                    "optional, note FROM rule_operations"
                )
            )
            ops = await session.execute(
                text(
                    "SELECT operation, name, machine_kind, outsourced_by_default "
                    "FROM operation_types"
                )
            )
            threads = await session.execute(
                text(
                    "SELECT designation, nominal_d_mm, pitch_mm, series, tap_drill_cut_mm, "
                    "tap_drill_form_mm FROM metric_threads"
                )
            )
            holes = await session.execute(
                text("SELECT thread, clearance_medium_mm, cbore_dia_mm FROM fastener_holes")
            )
            op_tools = await session.execute(
                text("SELECT operation, tool_type, preference FROM operation_tool_types")
            )
            kinds = (
                await session.execute(text("SELECT tool_type, machine_kind, name FROM tool_types"))
            ).all()
            groups = await session.execute(text("SELECT iso_group, name FROM iso_material_groups"))
            reams = await session.execute(
                text(
                    "SELECT dia_over_mm, dia_upto_mm, material_scope, allowance_min_mm, "
                    "allowance_max_mm FROM ream_allowances"
                )
            )
            return RuleBook(
                rules=[
                    Rule(r.rule_id, r.feature_type, r.priority, _json(r.conditions), r.description)
                    for r in rules
                ],
                steps=[
                    RuleStep(
                        s.rule_id,
                        s.seq,
                        s.operation,
                        s.preferred_tool_type,
                        s.size_rule,
                        _float(s.size_param),
                        s.optional,
                        s.note,
                    )
                    for s in steps
                ],
                operation_types=[
                    OperationType(o.operation, o.name, o.machine_kind, o.outsourced_by_default)
                    for o in ops
                ],
                threads=[
                    MetricThread(
                        t.designation,
                        float(t.nominal_d_mm),
                        float(t.pitch_mm),
                        t.series,
                        _float(t.tap_drill_cut_mm),
                        _float(t.tap_drill_form_mm),
                    )
                    for t in threads
                ],
                fastener_holes=[
                    FastenerHole(h.thread, _float(h.clearance_medium_mm), _float(h.cbore_dia_mm))
                    for h in holes
                ],
                ream_allowances=[
                    ReamAllowance(
                        float(r.dia_over_mm),
                        float(r.dia_upto_mm),
                        r.material_scope,
                        float(r.allowance_min_mm),
                        float(r.allowance_max_mm),
                    )
                    for r in reams
                ],
                operation_tool_types=[
                    OperationToolType(o.operation, o.tool_type, o.preference) for o in op_tools
                ],
                tool_type_kinds={k.tool_type: k.machine_kind for k in kinds},
                tool_type_names={k.tool_type: k.name for k in kinds},
                iso_group_names={g.iso_group: g.name for g in groups},
            )

    async def material(self, material_code: str | None) -> MaterialGroup | None:
        if material_code is None:
            return None
        async with self.sessions() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT material_code, iso_group, hardness_hrc_typ FROM materials "
                        "WHERE material_code = :code"
                    ),
                    {"code": material_code},
                )
            ).first()
        return (
            MaterialGroup(row.material_code, row.iso_group, row.hardness_hrc_typ) if row else None
        )

    async def latest_confirmed_part_model(self, drawing_id: uuid.UUID) -> PartModel | None:
        """The highest confirmed version (a newer draft, if any, is not used)."""
        async with self.sessions() as session:
            return (
                await session.execute(
                    select(PartModel)
                    .where(PartModel.drawing_id == drawing_id, PartModel.status == "confirmed")
                    .order_by(PartModel.version.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()

    async def newest_part_model(self, drawing_id: uuid.UUID) -> tuple[int, str] | None:
        """Phase E: the drawing's highest part-model version and its status (any status)."""
        async with self.sessions() as session:
            row = (
                await session.execute(
                    select(PartModel.version, PartModel.status)
                    .where(PartModel.drawing_id == drawing_id)
                    .order_by(PartModel.version.desc())
                    .limit(1)
                )
            ).first()
        return (row.version, row.status) if row else None

    async def drawing_file_name(self, drawing_id: uuid.UUID) -> str | None:
        """Phase E: the drawing's file name, for the process sheet (Module 1's table, read)."""
        async with self.sessions() as session:
            return await session.scalar(
                text("SELECT file_name FROM drawings WHERE id = :d"), {"d": drawing_id}
            )

    async def part_model(self, part_model_id: uuid.UUID) -> PartModel | None:
        async with self.sessions() as session:
            return await session.get(PartModel, part_model_id)

    async def has_part_model(self, drawing_id: uuid.UUID) -> bool:
        async with self.sessions() as session:
            count = await session.scalar(
                select(func.count())
                .select_from(PartModel)
                .where(PartModel.drawing_id == drawing_id)
            )
        return bool(count)

    async def default_shop(self) -> str | None:
        async with self.sessions() as session:
            return await session.scalar(text("SELECT shop_code FROM shops WHERE is_default"))

    async def shop_exists(self, shop_code: str) -> bool:
        async with self.sessions() as session:
            found = await session.scalar(
                text("SELECT 1 FROM shops WHERE shop_code = :s"), {"s": shop_code}
            )
        return found is not None

    async def availability_as_of(self, shop_code: str) -> datetime | None:
        """The shop's latest availability change (tools or machines): the plan is as of then.

        Removals leave no inventory row behind, so the shop's inventory events count too.
        """
        async with self.sessions() as session:
            return await session.scalar(
                text(
                    "SELECT max(t) FROM ("
                    " SELECT availability_updated_at AS t FROM shop_tool_inventory"
                    " WHERE shop_code = :s"
                    " UNION ALL"
                    " SELECT availability_updated_at FROM shop_machines WHERE shop_code = :s"
                    " UNION ALL"
                    " SELECT changed_at FROM inventory_events WHERE shop_code = :s"
                    ") x"
                ),
                {"s": shop_code},
            )

    def shop_tools(self, shop_code: str) -> "ShopTools":
        return ShopTools(self.sessions, shop_code)

    # ── Phase F: the constraints chat ────────────────────────────────────────
    async def tool_attributes(self, tool_codes: list[str]) -> dict[str, ToolAttrs]:
        """Substrate, coating, hand, tool type, nose radius and chipbreaker of each catalogue
        tool, as listed."""
        if not tool_codes:
            return {}
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT tool_code, substrate_code, coating, hand, tool_type, re_mm, "
                        "chipbreaker_class FROM tools WHERE tool_code = ANY(:codes)"
                    ),
                    {"codes": list(tool_codes)},
                )
            ).all()
        return {
            r.tool_code: ToolAttrs(
                r.substrate_code,
                r.coating,
                r.hand,
                r.tool_type,
                float(r.re_mm) if r.re_mm is not None else None,
                r.chipbreaker_class,
            )
            for r in rows
        }

    async def tool_specs(self, tool_codes: list[str]) -> dict[str, dict]:
        """Phase F5: the catalogue data the assistant compares tools by (read only): source,
        substrate, coating, flutes, cutting diameter, usable length, depth ratio, coolant
        through, hole tolerance."""
        if not tool_codes:
            return {}
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT tool_code, origin, vendor, substrate_code, coating, nof, dc_mm, "
                        "lu_mm, depth_ratio_max, coolant_through, hole_tol_capability "
                        "FROM tools WHERE tool_code = ANY(:codes)"
                    ),
                    {"codes": list(tool_codes)},
                )
            ).all()
        return {r.tool_code: dict(r._mapping) for r in rows}

    async def capabilities(self, operations: list[str]) -> dict[str, Capability]:
        """process_capability rows of the operations (the IT grade and Ra each can hold)."""
        if not operations:
            return {}
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT operation, it_best, it_typical, ra_best_um, ra_typical_um "
                        "FROM process_capability WHERE operation = ANY(:ops)"
                    ),
                    {"ops": list(operations)},
                )
            ).all()
        return {
            r.operation: Capability(
                r.operation, r.it_best, r.it_typical, _float(r.ra_best_um), _float(r.ra_typical_um)
            )
            for r in rows
        }


_TOOL_COLUMNS = (
    "t.tool_code, t.name, t.tool_type, t.origin, t.dc_mm, t.cw_mm, t.insert_interface, "
    "t.min_bore_mm, t.chipbreaker_class, t.hand, t.substrate_code, tt.is_insert, tt.is_holder, "
    "t.kapr_deg, t.dcon_mm, t.params, t.source_id, t.source_page, t.dimension_basis, "
    "t.hole_type, "
    "coalesce(i.qty_owned, 0) AS owned, coalesce(i.qty_available, 0) AS free"
)
# B2 (24 Dec 2026): a boring bar's reach, from its catalogue row only (nothing is assumed):
# a vendor bar's maximum overhang (OHX, ISO 13399 "Maximum overhang"; the first turning
# position's), else a generic bar's maximum overhang in steel as a multiple of its shank
# diameter (params max_overhang_steel_xD x dcon_mm). Neither: the reach is not known.
OHX_KEY = "OHX_TURNING_1"
XD_KEY = "max_overhang_steel_xD"


def bar_reach(r) -> tuple[float | None, str | None]:
    """(reach in mm, its source in words) of a tool row, or (None, None)."""
    if r.tool_type != "BORING_BAR":
        return None, None
    params = _json(r.params) if r.params else {}
    where = f"tooling data, source {r.source_id}" + (
        f", {r.source_page}" if getattr(r, "source_page", None) else ""
    )
    try:
        if params.get(OHX_KEY) is not None:
            v = float(params[OHX_KEY])
            return v, f"maximum overhang OHX {v:g} mm ({where})"
        if params.get(XD_KEY) is not None and r.dcon_mm is not None:
            x, d = float(params[XD_KEY]), float(r.dcon_mm)
            basis = f", {r.dimension_basis}" if getattr(r, "dimension_basis", None) else ""
            return round(x * d, 3), (
                f"maximum overhang in steel {x:g} × shank Ø{d:g} = {x * d:g} mm ({where}{basis})"
            )
    except (TypeError, ValueError):
        return None, None
    return None, None


# B2 (24 Dec 2026): the smallest bore a boring bar, internal grooving holder or threading bar
# enters, from its catalogue row only: tools.min_bore_mm, else a vendor bar's DMIN (ISO 13399
# "Minimum bore diameter"; the first turning position's). Neither: not known.
DMIN_KEY = "DMIN_1_TURNING_1"


def bar_min_bore(r) -> tuple[float | None, str | None]:
    """(minimum bore in mm, its source in words) of a tool row, or (None, None)."""
    where = f"tooling data, source {r.source_id}" + (
        f", {r.source_page}" if getattr(r, "source_page", None) else ""
    )
    if r.min_bore_mm is not None:
        v = float(r.min_bore_mm)
        return v, f"Ø{v:g}, {where}"
    params = _json(r.params) if r.params else {}
    try:
        if params.get(DMIN_KEY) is not None:
            v = float(params[DMIN_KEY])
            return v, f"Ø{v:g} (DMIN), {where}"
    except (TypeError, ValueError):
        return None, None
    return None, None


def _row(r, rating: str = "unrated") -> ToolRow:
    return ToolRow(
        tool_code=r.tool_code,
        name=r.name,
        tool_type=r.tool_type,
        origin=r.origin,
        dc_mm=_float(r.dc_mm),
        cw_mm=_float(r.cw_mm),
        rating=rating,
        insert_interface=r.insert_interface,
        is_insert=r.is_insert,
        is_holder=r.is_holder,
        min_bore_mm=(bore := bar_min_bore(r))[0],
        min_bore_basis=bore[1],
        owned=int(r.owned),
        free=int(r.free),
        chipbreaker_class=r.chipbreaker_class,
        hand=r.hand,
        kapr_deg=_float(r.kapr_deg),
        reach_mm=(reach := bar_reach(r))[0],
        reach_basis=reach[1],
        substrate_code=r.substrate_code,
        hole_type=r.hole_type,
    )


class ShopTools:
    """Phase B's tool search in one shop (the reference resolver's filters, tooling.py)."""

    EPS = 0.0005  # sizes are NUMERIC(7,3); equal within half a micron

    def __init__(self, sessions: Sessions, shop_code: str) -> None:
        self.sessions = sessions
        self.shop_code = shop_code

    async def find_tools(
        self, query: ToolQuery, iso_group: str | None, any_rating: bool = False
    ) -> list[ToolRow]:
        """any_rating: keep not_recommended tools too (Phase D's check of a hand-picked tool)."""
        where = ["t.tool_type = :tool_type", "t.is_active"]
        args: dict = {"shop": self.shop_code, "iso": iso_group, "tool_type": query.tool_type}
        q, e = query, self.EPS
        if q.thread_designation is not None:
            where.append("t.thread_designation = :thread")
            args["thread"] = q.thread_designation
        if q.pitch is not None:
            where.append("t.tp_mm BETWEEN :pitch_lo AND :pitch_hi")
            args |= {"pitch_lo": q.pitch - e, "pitch_hi": q.pitch + e}
        if q.min_thread_d_upto is not None:
            where.append("t.min_thread_d_mm <= :mtd")
            args["mtd"] = q.min_thread_d_upto
        if q.boring_size is not None:
            where.append("t.dc_mm <= :bs_hi AND t.dc_max_mm >= :bs_lo")
            args |= {"bs_hi": q.boring_size + e, "bs_lo": q.boring_size - e}
        if q.hole_tol_in is not None:
            where.append("t.hole_tol_capability = ANY(:tols)")
            args["tols"] = list(q.hole_tol_in)
        if q.dc_eq is not None:
            where.append("t.dc_mm BETWEEN :dc_eq_lo AND :dc_eq_hi")
            args |= {"dc_eq_lo": q.dc_eq - e, "dc_eq_hi": q.dc_eq + e}
        if q.dc_min is not None:
            where.append("t.dc_mm >= :dc_min")
            args["dc_min"] = q.dc_min - e
        if q.dc_max is not None:
            where.append("t.dc_mm <= :dc_max")
            args["dc_max"] = q.dc_max + e
        if q.cw_max is not None:
            where.append("t.cw_mm <= :cw_max")
            args["cw_max"] = q.cw_max + e
        if q.cw_eq is not None:
            where.append("t.cw_mm BETWEEN :cw_eq_lo AND :cw_eq_hi")
            args |= {"cw_eq_lo": q.cw_eq - e, "cw_eq_hi": q.cw_eq + e}
        if q.reach_min is not None:
            where.append("(t.lu_mm IS NULL OR t.lu_mm >= :reach)")
            args["reach"] = q.reach_min - e
        sql = (
            f"SELECT {_TOOL_COLUMNS}, coalesce(s.rating, 'unrated') AS rating "
            "FROM tools t JOIN tool_types tt ON tt.tool_type = t.tool_type "
            "LEFT JOIN shop_tool_inventory i ON i.tool_code = t.tool_code AND i.shop_code = :shop "
            "LEFT JOIN tool_material_suitability s ON s.tool_code = t.tool_code "
            "AND s.iso_group = :iso "
            "WHERE "
            + " AND ".join(where)
            + ("" if any_rating else " AND coalesce(s.rating, 'unrated') <> 'not_recommended'")
        )
        async with self.sessions() as session:
            rows = (await session.execute(text(sql), args)).all()
        return [_row(r, r.rating) for r in rows]

    async def tool(self, tool_code: str, iso_group: str | None) -> tuple[ToolRow, bool] | None:
        """One catalogue tool with its counts in the shop and its rating, and is_active."""
        sql = (
            f"SELECT {_TOOL_COLUMNS}, coalesce(s.rating, 'unrated') AS rating, t.is_active "
            "FROM tools t JOIN tool_types tt ON tt.tool_type = t.tool_type "
            "LEFT JOIN shop_tool_inventory i ON i.tool_code = t.tool_code AND i.shop_code = :shop "
            "LEFT JOIN tool_material_suitability s ON s.tool_code = t.tool_code "
            "AND s.iso_group = :iso WHERE t.tool_code = :code"
        )
        async with self.sessions() as session:
            r = (
                await session.execute(
                    text(sql), {"shop": self.shop_code, "iso": iso_group, "code": tool_code}
                )
            ).first()
        return (_row(r, r.rating), bool(r.is_active)) if r else None

    async def statuses(self, tool_codes: list[str]) -> dict[str, str]:
        """ready / waiting / outsource of each tool in the shop now."""
        if not tool_codes:
            return {}
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT t.tool_code, coalesce(i.qty_owned, 0) AS owned, "
                        "coalesce(i.qty_available, 0) AS free FROM tools t "
                        "LEFT JOIN shop_tool_inventory i ON i.tool_code = t.tool_code "
                        "AND i.shop_code = :shop WHERE t.tool_code = ANY(:codes)"
                    ),
                    {"shop": self.shop_code, "codes": list(tool_codes)},
                )
            ).all()
        return {
            r.tool_code: "ready" if r.free > 0 else "waiting" if r.owned > 0 else "outsource"
            for r in rows
        }

    async def partner_rows(self, query: PartnerQuery) -> list[ToolRow]:
        want = "tt.is_holder" if query.want_holder else "tt.is_insert"
        where = [want, "t.insert_interface = ANY(:ifaces)"]
        args: dict = {"shop": self.shop_code, "ifaces": list(query.interfaces)}
        if query.holder_types is not None:
            where.append("t.tool_type = ANY(:htypes)")
            args["htypes"] = list(query.holder_types)
        if query.bore_upto is not None:
            where.append("(t.min_bore_mm IS NULL OR t.min_bore_mm <= :bore)")
            args["bore"] = query.bore_upto
        if query.thread_d_upto is not None:
            where.append("(t.min_thread_d_mm IS NULL OR t.min_thread_d_mm <= :tdu)")
            args["tdu"] = query.thread_d_upto
        args["iso"] = query.iso_group
        sql = (
            f"SELECT {_TOOL_COLUMNS}, coalesce(s.rating, 'unrated') AS rating "
            "FROM tools t JOIN tool_types tt ON tt.tool_type = t.tool_type "
            "LEFT JOIN shop_tool_inventory i ON i.tool_code = t.tool_code AND i.shop_code = :shop "
            "LEFT JOIN tool_material_suitability s ON s.tool_code = t.tool_code "
            "AND s.iso_group = :iso "
            "WHERE "
            + " AND ".join(where)
            + " AND coalesce(s.rating, 'unrated') <> 'not_recommended'"
        )
        async with self.sessions() as session:
            rows = (await session.execute(text(sql), args)).all()
        return [_row(r, r.rating) for r in rows]

    async def largest_drill(self, tool_types: tuple[str, ...]) -> tuple[float, str] | None:
        async with self.sessions() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT dc_mm, tool_code FROM tools WHERE tool_type = ANY(:types) "
                        "AND is_active AND dc_mm IS NOT NULL ORDER BY dc_mm DESC, tool_code LIMIT 1"
                    ),
                    {"types": list(tool_types)},
                )
            ).first()
        return (float(row.dc_mm), row.tool_code) if row else None

    async def owned_machines(self, operation: str) -> list[tuple[str, str]]:
        """(machine_code, origin) of the shop's owned machines whose type can do the operation."""
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT sm.machine_code, m.origin FROM shop_machines sm "
                        "JOIN machines m ON m.machine_code = sm.machine_code "
                        "JOIN machine_type_operations mto ON mto.machine_type = m.machine_type "
                        "WHERE sm.shop_code = :s AND sm.qty_owned > 0 AND mto.operation = :op "
                        "ORDER BY 1"
                    ),
                    {"s": self.shop_code, "op": operation},
                )
            ).all()
        return [(r.machine_code, r.origin) for r in rows]
