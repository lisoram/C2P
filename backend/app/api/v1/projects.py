"""
/api/v1/projects: the user's folders of drawings. There is no delete.

GET   /projects                          your projects, the one worked on last first
POST  /projects                          create an empty one
GET   /projects/{project_id}             one project
PATCH /projects/{project_id}             rename it
GET   /projects/{project_id}/drawings    its drawings, with status and next step

Someone else's project is 404 (ownership.py). A drawing is uploaded into a project with
POST /drawings.
"""

import uuid

from fastapi import APIRouter, Depends, status

from app.api.v1.auth import require_user
from app.api.v1.errors import error_responses
from app.api.v1.ownership import require_own_project
from app.models.user import User
from app.schemas.project import ProjectCreate, ProjectDrawingOut, ProjectOut, ProjectRename
from app.services.drawing_repository import DrawingRepository, get_drawing_repository
from app.services.extraction.service import expire_if_stale
from app.services.project_repository import (
    ProjectRepository,
    ProjectSummary,
    get_project_repository,
)

router = APIRouter(prefix="/projects", tags=["projects"])


def stage_of(status: str, part_model_confirmed: bool, plan_approved: bool) -> tuple[str, str]:
    """(status shown, next step) of a drawing."""
    if status == "uploaded":
        return "reading", "wait"
    if status == "failed":
        return "failed", "upload_again"
    if status == "extracted":
        return "to_verify", "verify"
    if plan_approved:
        return "planned", "see_reports"
    return "verified", "process_plan" if part_model_confirmed else "part_model"


def _out(found: ProjectSummary) -> ProjectOut:
    p = found.project
    return ProjectOut(project_id=p.id, name=p.name, description=p.description,
                      drawing_count=found.drawing_count, created_at=p.created_at,
                      updated_at=found.updated_at)


@router.get("", response_model=list[ProjectOut], summary="Your projects")
async def list_projects(
    projects: ProjectRepository = Depends(get_project_repository),
    user: User = Depends(require_user),
) -> list[ProjectOut]:
    return [_out(p) for p in await projects.list_owned(user.id)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ProjectOut,
             summary="Create an empty project")
async def create_project(
    body: ProjectCreate,
    projects: ProjectRepository = Depends(get_project_repository),
    user: User = Depends(require_user),
) -> ProjectOut:
    project = await projects.create(owner_id=user.id, name=body.name,
                                    description=body.description or None)
    return _out(ProjectSummary(project, 0, project.updated_at))


@router.get("/{project_id}", response_model=ProjectOut, responses=error_responses(404),
            summary="One project")
async def get_project(
    project_id: uuid.UUID,
    projects: ProjectRepository = Depends(get_project_repository),
    user: User = Depends(require_user),
) -> ProjectOut:
    await require_own_project(projects, project_id, user.id)
    return _out(await projects.summary(project_id))


@router.patch("/{project_id}", response_model=ProjectOut, responses=error_responses(404),
              summary="Rename a project")
async def rename_project(
    project_id: uuid.UUID,
    body: ProjectRename,
    projects: ProjectRepository = Depends(get_project_repository),
    user: User = Depends(require_user),
) -> ProjectOut:
    await require_own_project(projects, project_id, user.id)
    await projects.rename(project_id, body.name)
    return _out(await projects.summary(project_id))


@router.get("/{project_id}/drawings", response_model=list[ProjectDrawingOut],
            responses=error_responses(404),
            summary="A project's drawings, newest first, with status and next step")
async def list_project_drawings(
    project_id: uuid.UUID,
    projects: ProjectRepository = Depends(get_project_repository),
    drawings: DrawingRepository = Depends(get_drawing_repository),
    user: User = Depends(require_user),
) -> list[ProjectDrawingOut]:
    await require_own_project(projects, project_id, user.id)
    out = []
    for row in await projects.drawings(project_id):
        d = await expire_if_stale(row.drawing, drawings)
        stage, next_step = stage_of(d.status, row.part_model_confirmed, row.plan_approved)
        out.append(ProjectDrawingOut(
            drawing_id=d.id, file_name=d.file_name, file_type=d.file_type,
            stage=stage, next_step=next_step, created_at=d.created_at))
    return out
