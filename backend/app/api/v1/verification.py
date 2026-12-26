"""
/api/v1/drawings/{id}/verification: review, correct and confirm an extraction.

GET   .../verification          state of the draft (created on the first GET)
PATCH .../verification          apply JSON Patch operations (manual edits and accepted bot ones)
POST  .../verification/bot      instruction -> proposed operations (never writes)
POST  .../verification/assistant  a message -> an answer, perhaps a proposal (never writes)
POST  .../verification/confirm  check requirements, add to the knowledge base, freeze
                                (each confirm stores the next numbered version)
POST  .../verification/reopen   edit a confirmed verification again
POST  .../verification/discard  drop those edits, back to the latest version
GET   .../verification/versions[/{n}]  confirmed versions
GET   /verifications            the user's verifications, for the verified-drawings list
"""

import uuid

from fastapi import APIRouter, Depends

from app.agents.verification_bot.nodes import Interpreter, get_bot_interpreter
from app.api.v1.auth import require_user
from app.api.v1.errors import error_responses
from app.api.v1.ownership import require_own_project
from app.models.user import User
from app.schemas.assistant import AssistantReply, AssistantRequest
from app.schemas.verification import (
    BotRequest,
    BotResponse,
    ConfirmRequest,
    PatchRequest,
    RevisionRequest,
    VerificationOut,
    VerifiedDrawing,
    VersionOut,
    VersionSummary,
)
from app.services.assistant.core import Model
from app.services.drawing_assistant.assistant import (
    answer_verification,
    get_drawing_assistant_model,
)
from app.services.drawing_assistant.verification import Draft
from app.services.drawing_repository import DrawingRepository, get_drawing_repository
from app.services.project_repository import ProjectRepository, get_project_repository
from app.services.verification.knowledge_base import KnowledgeBase, get_knowledge_base
from app.services.verification.repository import (
    VerificationRepository,
    get_verification_repository,
)
from app.services.verification.service import VerificationService

router = APIRouter(prefix="/drawings/{drawing_id}/verification", tags=["verification"])


def get_verification_service(
    drawings: DrawingRepository = Depends(get_drawing_repository),
    verifications: VerificationRepository = Depends(get_verification_repository),
) -> VerificationService:
    return VerificationService(drawings, verifications)


@router.get("", response_model=VerificationOut, responses=error_responses(404, 409),
            summary="Verification state (created from the extraction on first call)")
async def get_verification(
    drawing_id: uuid.UUID,
    service: VerificationService = Depends(get_verification_service),
) -> VerificationOut:
    return await service.get(drawing_id)


@router.patch("", response_model=VerificationOut, responses=error_responses(404, 409),
              summary="Edit the draft with JSON Patch operations")
async def patch_verification(
    drawing_id: uuid.UUID,
    request: PatchRequest,
    service: VerificationService = Depends(get_verification_service),
) -> VerificationOut:
    return await service.patch(drawing_id, request)


@router.post("/bot", response_model=BotResponse, responses=error_responses(404, 409, 503),
             summary="Ask the assistant for proposed changes (writes nothing)")
async def ask_verification_bot(
    drawing_id: uuid.UUID,
    request: BotRequest,
    service: VerificationService = Depends(get_verification_service),
    interpret: Interpreter = Depends(get_bot_interpreter),
) -> BotResponse:
    return await service.ask_bot(drawing_id, request, interpret)


@router.post("/assistant", response_model=AssistantReply,
             responses=error_responses(404, 409),
             summary="Ask the assistant about the draft (writes nothing)")
async def ask_drawing_assistant(
    drawing_id: uuid.UUID,
    request: AssistantRequest,
    service: VerificationService = Depends(get_verification_service),
    model: Model = Depends(get_drawing_assistant_model),
) -> AssistantReply:
    doc, confirmed, version = await service.read_draft(drawing_id, request.revision)
    return await answer_verification(model, drawing_id, Draft(doc, confirmed, version), request)


@router.post("/confirm", response_model=VerificationOut,
             responses=error_responses(404, 409, 503),
             summary="Confirm the draft and add it to the knowledge base")
async def confirm_verification(
    drawing_id: uuid.UUID,
    request: ConfirmRequest | None = None,
    service: VerificationService = Depends(get_verification_service),
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    user: User = Depends(require_user),
) -> VerificationOut:
    expected = request.expected_revision if request else None
    return await service.confirm(drawing_id, expected, knowledge_base, verified_by=user.name)


@router.post("/reopen", response_model=VerificationOut, responses=error_responses(404, 409),
             summary="Edit a confirmed verification again (the latest version stays valid)")
async def reopen_verification(
    drawing_id: uuid.UUID,
    request: RevisionRequest | None = None,
    service: VerificationService = Depends(get_verification_service),
) -> VerificationOut:
    return await service.reopen(drawing_id, request.expected_revision if request else None)


@router.post("/discard", response_model=VerificationOut, responses=error_responses(404, 409),
             summary="Discard edits made after reopening: back to the latest version")
async def discard_verification_edits(
    drawing_id: uuid.UUID,
    request: RevisionRequest | None = None,
    service: VerificationService = Depends(get_verification_service),
) -> VerificationOut:
    return await service.discard(drawing_id, request.expected_revision if request else None)


@router.get("/versions", response_model=list[VersionSummary],
            responses=error_responses(404, 409), summary="Confirmed versions, newest first")
async def list_verification_versions(
    drawing_id: uuid.UUID,
    service: VerificationService = Depends(get_verification_service),
) -> list[VersionSummary]:
    return await service.versions(drawing_id)


@router.get("/versions/{version}", response_model=VersionOut,
            responses=error_responses(404, 409), summary="One confirmed version")
async def get_verification_version(
    drawing_id: uuid.UUID,
    version: int,
    service: VerificationService = Depends(get_verification_service),
) -> VersionOut:
    return await service.version(drawing_id, version)


list_router = APIRouter(prefix="/verifications", tags=["verification"])


@list_router.get("", response_model=list[VerifiedDrawing], responses=error_responses(404, 422),
                 summary="Your verifications with their drawings, most recently changed first")
async def list_verifications(
    project_id: uuid.UUID | None = None,
    projects: ProjectRepository = Depends(get_project_repository),
    service: VerificationService = Depends(get_verification_service),
    user: User = Depends(require_user),
) -> list[VerifiedDrawing]:
    if project_id is not None:
        await require_own_project(projects, project_id, user.id)
    return await service.list_all(user.id, project_id)
