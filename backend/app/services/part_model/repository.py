"""
Module 2.5: all database reads/writes for part models.

Concurrency:
- generation_lock: one generation per drawing at a time. A transaction-scoped Postgres
  advisory lock is taken before the (slow) Gemini call and held until the new version is
  committed; a second generation for the same drawing gets 409 GENERATION_IN_PROGRESS at
  once. Being transaction-scoped, the lock goes away with the transaction - also when the
  request fails or the server dies - so it can never stay stuck.
- Versions: max + 1, computed inside that lock, so two generations never get the same
  number; rows are never deleted, so a number is never reused.
- Revisions are counted per DRAWING, not per row: a new version starts one above the
  highest revision the drawing has had. A client still holding an older version's
  revision therefore can never match the new version by accident.
- update / confirm: the revision (and "not confirmed") is compared inside the UPDATE, so
  there is no last-write-wins; a confirmed row also has a trigger refusing any update.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import AsyncSessionLocal
from app.core.errors import AppError
from app.core.timeutils import now_ist
from app.models.drawing import Drawing
from app.models.part_model import PartModel, StockCatalogItem
from app.models.verification import Verification, VerificationVersion
from app.services.part_model.material import MaterialLookup

Sessions = async_sessionmaker[AsyncSession]

LOCK_KEY = "part_model:{drawing_id}"
LOCK_SQL = text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))")


def get_part_model_sessions() -> Sessions:
    """FastAPI dependency. Tests override it to point at a temporary database."""
    return AsyncSessionLocal


@dataclass(frozen=True)
class Snapshot:
    """The confirmed verification snapshot a part model is built from."""

    verification_id: uuid.UUID
    version: int
    verified_json: dict


class PartModelRepository:
    def __init__(self, sessions: Sessions) -> None:
        self.sessions = sessions

    # ── reads ────────────────────────────────────────────────────────────────
    async def drawing(self, drawing_id: uuid.UUID) -> Drawing | None:
        async with self.sessions() as session:
            return await session.get(Drawing, drawing_id)

    async def confirmed_snapshot(self, drawing_id: uuid.UUID) -> Snapshot | None:
        """The latest confirmed verification version, only while the verification is
        confirmed (a verification reopened for editing does not count)."""
        async with self.sessions() as session:
            row = (
                await session.execute(
                    select(VerificationVersion)
                    .join(
                        Verification,
                        (Verification.id == VerificationVersion.verification_id)
                        & (Verification.confirmed_version == VerificationVersion.version),
                    )
                    .where(
                        Verification.drawing_id == drawing_id,
                        Verification.status == "confirmed",
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                return None
            return Snapshot(row.verification_id, row.version, row.verified_json)

    async def snapshot(self, verification_id: uuid.UUID, version: int) -> dict:
        async with self.sessions() as session:
            return (
                await session.execute(
                    select(VerificationVersion.verified_json).where(
                        VerificationVersion.verification_id == verification_id,
                        VerificationVersion.version == version,
                    )
                )
            ).scalar_one()

    async def material_lookup(self) -> MaterialLookup:
        """Aliases + materials rows, for matching the drawing's material (material.py)."""
        aliases = await self.material_aliases()
        async with self.sessions() as session:
            rows = await session.execute(
                text(
                    "SELECT material_code, category, common_name, aisi_sae, en_name, "
                    "en_number, uns FROM materials"
                )
            )
            materials = [dict(r._mapping) for r in rows]
        return MaterialLookup(aliases=aliases, materials=materials)

    async def material_aliases(self) -> dict[str, str]:
        async with self.sessions() as session:
            rows = await session.execute(
                text("SELECT alias_normalized, material_code FROM material_aliases")
            )
            return {alias: code for alias, code in rows}

    async def material_codes(self) -> set[str]:
        async with self.sessions() as session:
            return set(await session.scalars(text("SELECT material_code FROM materials")))

    async def materials(self) -> list[dict]:
        async with self.sessions() as session:
            rows = await session.execute(
                text(
                    "SELECT material_code, common_name, category FROM materials "
                    "ORDER BY category, common_name, material_code"
                )
            )
            return [dict(r._mapping) for r in rows]

    async def stock_catalog(
        self, *, material_code: str | None = None, shape: str | None = None
    ) -> list[StockCatalogItem]:
        query = select(StockCatalogItem).order_by(
            StockCatalogItem.material_code, StockCatalogItem.shape, StockCatalogItem.id
        )
        if material_code is not None:
            query = query.where(StockCatalogItem.material_code == material_code)
        if shape is not None:
            query = query.where(StockCatalogItem.shape == shape)
        async with self.sessions() as session:
            return list(await session.scalars(query))

    async def latest(self, drawing_id: uuid.UUID) -> PartModel | None:
        async with self.sessions() as session:
            return (
                await session.execute(
                    select(PartModel)
                    .where(PartModel.drawing_id == drawing_id)
                    .order_by(PartModel.version.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()

    # ── generation ───────────────────────────────────────────────────────────
    @asynccontextmanager
    async def generation_lock(self, drawing_id: uuid.UUID) -> AsyncIterator["_Generation"]:
        """Hold the drawing's generation lock for the whole block (409 if another
        generation holds it). Whatever is inserted through the yielded object commits at
        the end of the block; on an error nothing is written."""
        async with self.sessions() as session, session.begin():
            got = await session.scalar(LOCK_SQL, {"key": LOCK_KEY.format(drawing_id=drawing_id)})
            if not got:
                raise AppError(
                    409,
                    "GENERATION_IN_PROGRESS",
                    "A part model is already being generated for this drawing. Wait for it "
                    "to finish (up to a few minutes), then reload.",
                    {"drawing_id": str(drawing_id)},
                )
            yield _Generation(session, drawing_id)

    # ── edits ────────────────────────────────────────────────────────────────
    async def update_draft(
        self,
        part_model_id: uuid.UUID,
        *,
        expected_revision: int,
        features_json: dict,
        stock_json: dict | None,
        status: str,
    ) -> PartModel | None:
        """None if the revision moved on or the row is confirmed."""
        async with self.sessions() as session, session.begin():
            return (
                await session.execute(
                    update(PartModel)
                    .where(
                        PartModel.id == part_model_id,
                        PartModel.revision == expected_revision,
                        PartModel.status != "confirmed",
                    )
                    .values(
                        features_json=features_json,
                        stock_json=stock_json,
                        status=status,
                        revision=expected_revision + 1,
                        updated_at=now_ist(),
                    )
                    .returning(PartModel)
                )
            ).scalar_one_or_none()

    async def confirm(
        self, part_model_id: uuid.UUID, *, expected_revision: int, confirmed_by: str | None
    ) -> PartModel | None:
        """None if the revision moved on or the row is already confirmed."""
        now = now_ist()
        async with self.sessions() as session, session.begin():
            return (
                await session.execute(
                    update(PartModel)
                    .where(
                        PartModel.id == part_model_id,
                        PartModel.revision == expected_revision,
                        PartModel.status != "confirmed",
                    )
                    .values(
                        status="confirmed",
                        confirmed_at=now,
                        confirmed_by=confirmed_by,
                        revision=expected_revision + 1,
                        updated_at=now,
                    )
                    .returning(PartModel)
                )
            ).scalar_one_or_none()


class _Generation:
    def __init__(self, session: AsyncSession, drawing_id: uuid.UUID) -> None:
        self._session = session
        self._drawing_id = drawing_id

    async def insert(
        self,
        *,
        verification_id: uuid.UUID,
        verification_version: int,
        features_json: dict,
        stock_json: dict | None,
        status: str,
        generated_by: str,
        generation_json: dict,
        created_at: datetime | None = None,
    ) -> PartModel:
        version, revision = (
            await self._session.execute(
                select(
                    func.coalesce(func.max(PartModel.version), 0) + 1,
                    func.coalesce(func.max(PartModel.revision), 0) + 1,
                ).where(PartModel.drawing_id == self._drawing_id)
            )
        ).one()
        now = created_at or now_ist()
        row = PartModel(
            id=uuid.uuid4(),
            drawing_id=self._drawing_id,
            verification_id=verification_id,
            verification_version=verification_version,
            version=version,
            features_json=features_json,
            stock_json=stock_json,
            status=status,
            generated_by=generated_by,
            generation_json=generation_json,
            revision=revision,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        await self._session.flush()
        return row
