"""Request/response models for /api/v1/projects. Timestamps are returned in IST."""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.core.timeutils import ISTDatetime

NAME_MAX = 100  # the column sizes (migration 0012)
DESCRIPTION_MAX = 500

_NO_CONTROL = r"^[^\x00-\x1f\x7f]*$"
ProjectName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX, pattern=_NO_CONTROL),
]
ProjectDescription = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX, pattern=_NO_CONTROL),
]


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName
    description: ProjectDescription | None = None  # empty is saved as none


class ProjectRename(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName


class ProjectOut(BaseModel):
    project_id: uuid.UUID
    name: str
    description: str | None = None
    drawing_count: int
    created_at: ISTDatetime
    updated_at: ISTDatetime  # latest rename, upload or work on any of its drawings


DrawingStage = Literal["reading", "failed", "to_verify", "verified", "planned"]
NextStep = Literal["wait", "upload_again", "verify", "part_model", "process_plan", "see_reports"]


class ProjectDrawingOut(BaseModel):
    """One row of a project's table."""

    drawing_id: uuid.UUID
    file_name: str
    file_type: str
    stage: DrawingStage
    next_step: NextStep
    created_at: ISTDatetime
