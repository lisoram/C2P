"""
/api/v1/drawings/{id}/verification: review, correct and confirm an extraction.

GET   .../verification          state of the draft (created on the first GET)
PATCH .../verification          apply JSON Patch operations (manual edits and accepted bot ones)
POST  .../verification/bot      instruction -> proposed operations (never writes)
POST  .../verification/confirm  check requirements, add to the knowledge base, freeze
"""

import uuid

from fastapi import APIRouter, Depends

from app.agents.verification_bot.nodes import Interpreter, get_bot_interpreter
from app.api.v1.errors import error_responses
from app.schemas.verification import (
    BotRequest,
    BotResponse,
    ConfirmRequest,
    PatchRequest,
    VerificationOut,
)
from app.services.drawing_repository import DrawingRepository, get_drawing_repository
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


@router.post("/confirm", response_model=VerificationOut,
             responses=error_responses(404, 409, 503),
             summary="Confirm the draft and add it to the knowledge base")
async def confirm_verification(
    drawing_id: uuid.UUID,
    request: ConfirmRequest | None = None,
    service: VerificationService = Depends(get_verification_service),
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
) -> VerificationOut:
    expected = request.expected_revision if request else None
    return await service.confirm(drawing_id, expected, knowledge_base)
