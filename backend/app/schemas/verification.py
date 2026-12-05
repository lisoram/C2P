"""
Request/response models for /api/v1/drawings/{id}/verification.

`verified_json` is typed as a plain object here so stored data is returned exactly
as it is; app/openapi.py documents it as ExtractionResult for type generation.
"""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.core.timeutils import ISTDatetime

VerificationStatus = Literal["pending", "blocked_missing_fields", "confirmed"]


class PatchOperation(BaseModel):
    """One RFC 6902 operation. move / copy / test are not supported."""

    op: Literal["add", "replace", "remove"]
    path: str = Field(description="JSON Pointer under a list section, e.g. /dimensions/2/value")
    value: Any = Field(default=None, description="Required for add and replace")


class PatchRequest(BaseModel):
    expected_revision: int
    operations: list[PatchOperation] = Field(min_length=1)


class ConfirmRequest(BaseModel):
    expected_revision: int | None = Field(
        default=None, description="If given, confirm only if the draft is still at this revision"
    )


class DanglingReference(BaseModel):
    code: Literal["DANGLING_REFERENCE"]
    section: str
    item_id: str
    field: Literal["feature_ref", "dimension_ref"]
    ref: str
    message: str


class VerificationOut(BaseModel):
    verification_id: uuid.UUID
    drawing_id: uuid.UUID
    extraction_id: uuid.UUID
    status: VerificationStatus
    revision: int
    verified_json: dict[str, Any]
    missing_fields: list[str]
    can_confirm: bool
    warnings: list[DanglingReference]
    verified_by: str | None = None
    verified_at: ISTDatetime | None = None
    created_at: ISTDatetime
    updated_at: ISTDatetime


class BotRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    revision: int


class Change(BaseModel):
    path: str
    before: Any = None
    after: Any = None


class BotProposal(BaseModel):
    status: Literal["proposed"]
    operations: list[PatchOperation]
    changes: list[Change]
    based_on_revision: int


class BotClarification(BaseModel):
    status: Literal["clarification_needed"]
    question: str


BotResponse = Annotated[BotProposal | BotClarification, Field(discriminator="status")]
