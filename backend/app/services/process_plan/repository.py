"""
Module 4: database reads for the process plan. Read-only in Phase A.

The tooling tables are read with plain SQL (as Module 2.5 reads `materials`): they are
defined by app/db/sql/001_tooling_reference.sql, not by SQLAlchemy models, and Module 3's
app/db/tooling_tables.py is left unchanged. Part models are read through Module 2.5's ORM
model; only confirmed rows are used (a confirmed row never changes).
"""

import json
import uuid
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import AsyncSessionLocal
from app.models.part_model import PartModel
from app.services.process_plan.rulebook import (
    MaterialGroup,
    MetricThread,
    OperationType,
    Rule,
    RuleBook,
    RuleStep,
)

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
                text("SELECT designation, nominal_d_mm, pitch_mm, series FROM metric_threads")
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
                    MetricThread(t.designation, float(t.nominal_d_mm), float(t.pitch_mm), t.series)
                    for t in threads
                ],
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

    async def has_part_model(self, drawing_id: uuid.UUID) -> bool:
        async with self.sessions() as session:
            count = await session.scalar(
                select(func.count())
                .select_from(PartModel)
                .where(PartModel.drawing_id == drawing_id)
            )
        return bool(count)
