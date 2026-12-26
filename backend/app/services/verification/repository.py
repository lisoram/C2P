"""
All Postgres reads/writes for verifications (tests swap this for an in-memory fake).

Concurrency:
- create_if_absent: two first GETs at once still give one row (UNIQUE drawing_id).
- update_draft: the revision is compared inside the UPDATE, so there is no
  last-write-wins; a confirmed row never changes.
- locked: confirm (and discard) hold a row lock while they write, so no edit or
  second confirm can slip in between.
- reopen: only a confirmed row can be reopened, checked inside the UPDATE.
"""

import uuid
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.db import AsyncSessionLocal
from app.core.timeutils import now_ist
from app.models.drawing import Drawing
from app.models.verification import Verification, VerificationVersion


class _LockedVerification:
    def __init__(self, session, row: Verification) -> None:
        self._session = session
        self.row = row

    async def confirm(self, *, verified_by: str, verified_at: datetime) -> int:
        """
        Freeze the verification, store it as the next version and mark the drawing
        'verified' (same transaction). Returns the new version number.
        """
        version = (self.row.confirmed_version or 0) + 1
        self._session.add(VerificationVersion(
            id=uuid.uuid4(), verification_id=self.row.id, version=version,
            verified_json=self.row.verified_json, verified_by=verified_by,
            verified_at=verified_at))
        self.row.confirmed_version = version
        self.row.status = "confirmed"
        self.row.verified_by = verified_by
        self.row.verified_at = verified_at
        self.row.updated_at = verified_at
        await self._session.execute(
            update(Drawing).where(Drawing.id == self.row.drawing_id).values(status="verified"))
        await self._session.flush()
        return version

    async def discard(self) -> None:
        """Drop the reopened draft: back to the latest confirmed version, unchanged."""
        result = await self._session.execute(
            select(VerificationVersion).where(
                VerificationVersion.verification_id == self.row.id,
                VerificationVersion.version == self.row.confirmed_version))
        latest = result.scalar_one()
        self.row.verified_json = latest.verified_json
        self.row.verified_by, self.row.verified_at = latest.verified_by, latest.verified_at
        self.row.status = "confirmed"
        self.row.revision += 1
        self.row.updated_at = now_ist()
        await self._session.flush()


class VerificationRepository:
    async def get_by_drawing(self, drawing_id: uuid.UUID) -> Verification | None:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(Verification).where(Verification.drawing_id == drawing_id))
            return result.scalar_one_or_none()

    async def create_if_absent(
        self, *, drawing_id: uuid.UUID, extraction_id: uuid.UUID, verified_json: dict,
        status: str,
    ) -> Verification:
        now = now_ist()
        async with AsyncSessionLocal() as session:
            async with session.begin():
                await session.execute(
                    insert(Verification)
                    .values(id=uuid.uuid4(), drawing_id=drawing_id, extraction_id=extraction_id,
                            verified_json=verified_json, revision=1, status=status,
                            created_at=now, updated_at=now)
                    .on_conflict_do_nothing(index_elements=["drawing_id"]))
        return await self.get_by_drawing(drawing_id)

    async def update_draft(
        self, verification_id: uuid.UUID, *, expected_revision: int, verified_json: dict,
        status: str,
    ) -> Verification | None:
        """Write the new draft. None if the revision moved on or the row is confirmed."""
        async with AsyncSessionLocal() as session:
            async with session.begin():
                result = await session.execute(
                    update(Verification)
                    .where(Verification.id == verification_id,
                           Verification.revision == expected_revision,
                           Verification.status != "confirmed")
                    .values(verified_json=verified_json, status=status,
                            revision=expected_revision + 1, updated_at=now_ist())
                    .returning(Verification))
                return result.scalar_one_or_none()

    async def set_status(self, verification_id: uuid.UUID, revision: int, status: str) -> None:
        """Store a recomputed gate status (not an edit: revision and updated_at stay)."""
        async with AsyncSessionLocal() as session:
            async with session.begin():
                await session.execute(
                    update(Verification)
                    .where(Verification.id == verification_id,
                           Verification.revision == revision,
                           Verification.status != "confirmed")
                    .values(status=status))

    async def reopen(
        self, verification_id: uuid.UUID, *, status: str, expected_revision: int | None,
    ) -> Verification | None:
        """Confirmed -> editable draft. None if not confirmed or the revision moved on."""
        conditions = [Verification.id == verification_id, Verification.status == "confirmed"]
        if expected_revision is not None:
            conditions.append(Verification.revision == expected_revision)
        async with AsyncSessionLocal() as session:
            async with session.begin():
                result = await session.execute(
                    update(Verification).where(*conditions)
                    .values(status=status, revision=Verification.revision + 1,
                            updated_at=now_ist())
                    .returning(Verification))
                return result.scalar_one_or_none()

    async def list_versions(self, verification_id: uuid.UUID) -> list[VerificationVersion]:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(VerificationVersion)
                .where(VerificationVersion.verification_id == verification_id)
                .order_by(VerificationVersion.version.desc()))
            return list(result.scalars())

    async def get_version(
        self, verification_id: uuid.UUID, version: int,
    ) -> VerificationVersion | None:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(VerificationVersion).where(
                    VerificationVersion.verification_id == verification_id,
                    VerificationVersion.version == version))
            return result.scalar_one_or_none()

    async def list_with_drawings(
        self, owner_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> list[tuple[Verification, Drawing]]:
        """The user's verifications with their drawings, most recently changed first."""
        query = (select(Verification, Drawing)
                 .join(Drawing, Drawing.id == Verification.drawing_id)
                 .where(Drawing.owner_id == owner_id))
        if project_id is not None:
            query = query.where(Drawing.project_id == project_id)
        async with AsyncSessionLocal() as session:
            result = await session.execute(query.order_by(Verification.updated_at.desc()))
            return [(v, d) for v, d in result.all()]

    @asynccontextmanager
    async def locked(self, verification_id: uuid.UUID):
        """One transaction with the row locked. Commits on success, rolls back on error."""
        async with AsyncSessionLocal() as session:
            async with session.begin():
                result = await session.execute(
                    select(Verification)
                    .where(Verification.id == verification_id)
                    .with_for_update())
                yield _LockedVerification(session, result.scalar_one())


def get_verification_repository() -> VerificationRepository:
    """FastAPI dependency (overridden in tests)."""
    return VerificationRepository()
