"""
All Postgres reads/writes for drawings and extractions live here, so the API
layer and the extraction service never write SQL directly (and tests can swap
this class for an in-memory fake).

Every method opens its own short session: the extraction runs in a background
task after the request's session is gone.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import AsyncSessionLocal
from app.core.timeutils import now_ist
from app.models.drawing import Drawing, Extraction
from app.models.project import EARLIER_DRAWINGS, Project

MAX_ERROR_DETAIL_CHARS = 2000


async def _earlier_drawings_project(session: AsyncSession, owner_id: uuid.UUID) -> uuid.UUID:
    """The user's "Earlier drawings" project, made if they have none. Where an upload goes
    until uploading asks which project."""
    # two first uploads at once must not make two projects; released at commit
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(str(owner_id)))))
    found = await session.scalar(
        select(Project.id)
        .where(Project.owner_id == owner_id, Project.name == EARLIER_DRAWINGS)
        .order_by(Project.created_at)
        .limit(1)
    )
    if found is not None:
        return found
    project = Project(id=uuid.uuid4(), owner_id=owner_id, name=EARLIER_DRAWINGS)
    session.add(project)
    await session.flush()  # the drawing's foreign key needs the row
    return project.id


class DrawingRepository:
    async def create(
        self, *, file_name: str, file_type: str, mongo_file_id: str, owner_id: uuid.UUID,
        project_id: uuid.UUID | None = None,
    ) -> Drawing:
        drawing = Drawing(
            id=uuid.uuid4(),
            file_name=file_name,
            file_type=file_type,
            mongo_file_id=mongo_file_id,
            owner_id=owner_id,
            project_id=project_id,
            status="uploaded",
            created_at=now_ist(),
        )
        async with AsyncSessionLocal() as session:
            if owner_id is not None and project_id is None:
                drawing.project_id = await _earlier_drawings_project(session, owner_id)
            session.add(drawing)
            await session.commit()
        return drawing

    async def get(self, drawing_id: uuid.UUID) -> Drawing | None:
        async with AsyncSessionLocal() as session:
            return await session.get(Drawing, drawing_id)

    async def list_owned(
        self, owner_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> list[Drawing]:
        query = select(Drawing).where(Drawing.owner_id == owner_id)
        if project_id is not None:
            query = query.where(Drawing.project_id == project_id)
        async with AsyncSessionLocal() as session:
            result = await session.execute(query.order_by(Drawing.created_at.desc()))
            return list(result.scalars())

    async def get_latest_extraction(self, drawing_id: uuid.UUID) -> Extraction | None:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(Extraction)
                .where(Extraction.drawing_id == drawing_id)
                .order_by(Extraction.extracted_at.desc())
                .limit(1)
            )
            return result.scalar_one_or_none()

    async def save_extraction(
        self, drawing_id: uuid.UUID, raw_json: dict, checks_json: dict
    ) -> bool:
        """
        Store the extraction and mark the drawing 'extracted', in one transaction.
        Only succeeds while the drawing is still 'uploaded': if the sweeper already
        marked it INTERRUPTED, the late result is discarded (returns False).
        """
        extracted_at = now_ist()
        async with AsyncSessionLocal() as session:
            async with session.begin():
                result = await session.execute(
                    update(Drawing)
                    .where(Drawing.id == drawing_id, Drawing.status == "uploaded")
                    .values(status="extracted", extracted_at=extracted_at,
                            error_code=None, error_detail=None)
                )
                if result.rowcount != 1:
                    return False
                session.add(
                    Extraction(
                        id=uuid.uuid4(),
                        drawing_id=drawing_id,
                        raw_json=raw_json,
                        checks_json=checks_json,
                        extracted_at=extracted_at,
                    )
                )
        return True

    async def mark_failed(
        self, drawing_id: uuid.UUID, error_code: str, error_detail: str
    ) -> bool:
        """Mark failed only if still 'uploaded'. Returns True if a row changed."""
        async with AsyncSessionLocal() as session:
            async with session.begin():
                result = await session.execute(
                    update(Drawing)
                    .where(Drawing.id == drawing_id, Drawing.status == "uploaded")
                    .values(status="failed", error_code=error_code,
                            error_detail=error_detail[:MAX_ERROR_DETAIL_CHARS])
                )
        return result.rowcount == 1

    async def fail_stale_uploads(self, older_than: timedelta, error_detail: str) -> int:
        """Mark drawings stuck in 'uploaded' for longer than `older_than` as INTERRUPTED."""
        cutoff: datetime = now_ist() - older_than
        async with AsyncSessionLocal() as session:
            async with session.begin():
                result = await session.execute(
                    update(Drawing)
                    .where(Drawing.status == "uploaded", Drawing.created_at < cutoff)
                    .values(status="failed", error_code="INTERRUPTED",
                            error_detail=error_detail)
                )
        return result.rowcount


def get_drawing_repository() -> DrawingRepository:
    """FastAPI dependency (overridden in tests)."""
    return DrawingRepository()
