"""
All Postgres reads/writes for projects (tests can swap this class). Like the drawing
repository, every method opens its own short session.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select

from app.core.db import AsyncSessionLocal
from app.core.timeutils import now_ist
from app.models.drawing import Drawing
from app.models.part_model import PartModel
from app.models.process_plan import ProcessPlan
from app.models.project import Project
from app.models.verification import Verification


@dataclass
class ProjectSummary:
    project: Project
    drawing_count: int
    updated_at: datetime  # latest rename, upload or work on any of its drawings


@dataclass
class DrawingProgress:
    drawing: Drawing
    part_model_confirmed: bool
    plan_approved: bool


def _summaries(*where):
    # greatest() skips the NULLs of a project or drawing with nothing there yet
    last = func.greatest(
        Project.updated_at,
        func.max(Drawing.created_at),
        func.max(Drawing.extracted_at),
        func.max(Verification.updated_at),
        func.max(PartModel.updated_at),
        func.max(ProcessPlan.updated_at),
    ).label("last_activity")
    return (
        select(Project, func.count(Drawing.id.distinct()), last)
        .outerjoin(Drawing, Drawing.project_id == Project.id)
        .outerjoin(Verification, Verification.drawing_id == Drawing.id)
        .outerjoin(PartModel, PartModel.drawing_id == Drawing.id)
        .outerjoin(ProcessPlan, ProcessPlan.drawing_id == Drawing.id)
        .where(*where)
        .group_by(Project.id)
        .order_by(last.desc(), Project.created_at.desc())
    )


class ProjectRepository:
    async def create(self, *, owner_id: uuid.UUID, name: str, description: str | None) -> Project:
        now = now_ist()
        project = Project(id=uuid.uuid4(), owner_id=owner_id, name=name, description=description,
                          created_at=now, updated_at=now)
        async with AsyncSessionLocal() as session:
            session.add(project)
            await session.commit()
        return project

    async def get(self, project_id: uuid.UUID) -> Project | None:
        async with AsyncSessionLocal() as session:
            return await session.get(Project, project_id)

    async def list_owned(self, owner_id: uuid.UUID) -> list[ProjectSummary]:
        """The user's projects, the one worked on last first."""
        async with AsyncSessionLocal() as session:
            result = await session.execute(_summaries(Project.owner_id == owner_id))
            return [ProjectSummary(*row) for row in result.all()]

    async def summary(self, project_id: uuid.UUID) -> ProjectSummary | None:
        async with AsyncSessionLocal() as session:
            row = (await session.execute(_summaries(Project.id == project_id))).first()
            return ProjectSummary(*row) if row else None

    async def rename(self, project_id: uuid.UUID, name: str) -> None:
        async with AsyncSessionLocal() as session, session.begin():
            project = await session.get(Project, project_id)
            project.name = name
            project.updated_at = now_ist()

    async def drawings(self, project_id: uuid.UUID) -> list[DrawingProgress]:
        """The project's drawings, newest first, with how far each one has got."""
        confirmed = (
            select(PartModel.id)
            .where(PartModel.drawing_id == Drawing.id, PartModel.status == "confirmed")
            .exists()
        )
        approved = (
            select(ProcessPlan.id)
            .where(ProcessPlan.drawing_id == Drawing.id, ProcessPlan.status == "approved")
            .exists()
        )
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(Drawing, confirmed, approved)
                .where(Drawing.project_id == project_id)
                .order_by(Drawing.created_at.desc())
            )
            return [DrawingProgress(*row) for row in result.all()]


def get_project_repository() -> ProjectRepository:
    """FastAPI dependency (overridden in tests)."""
    return ProjectRepository()
