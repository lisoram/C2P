"""
/api/v1/drawings/{id}/process-plan: the drawing's process plan (Module 4, Phase D).

POST  .../process-plan                 plan a new draft from the latest confirmed part model
                                       (Phases A-C; 409 while a draft exists)
GET   .../process-plan                 the latest version that is not discarded, with its
                                       review items and the part-model / availability flags
GET   .../process-plan/versions        every version (draft, approved, discarded)
GET   .../process-plan/versions/{n}    one version
GET   .../process-plan/versions/{n}/steps/{step_key}/tool-options
                                       the tools the plan's search finds for one step (Phase E)
GET   .../process-plan/versions/{n}/pdf
                                       the process sheet of an approved version (Phase E)
PATCH .../process-plan                 edit (change a tool, move or delete a step); on the
                                       latest approved version this creates the next draft
PATCH .../process-plan/versions/{n}/name
                                       name a version, or remove its name (any status)
POST  .../process-plan/approve         approve a draft (every review item acknowledged)
POST  .../process-plan/discard         discard the draft (the row and its number stay)
POST  .../process-plan/chat            a fixed question about a version (Phase F1): the
                                       answer, the facts, what it cannot answer, and a
                                       proposal (a table of tool changes) where it has one
POST  .../process-plan/chat/accept     accept that proposal: all its edits or none, as one
                                       PATCH (an approved version: creates the next draft)
POST  .../process-plan/chat/understand a message in the user's words (Phase F2): read by one
                                       model call as one fixed question, checked by code, and
                                       answered as that question; or a clarification
POST  .../process-plan/chat/converse   a free message to the assistant (Phase F5): the model
                                       answers from read-only lookups that code runs, and its
                                       reply is checked by code; a proposal it found is shown
                                       as the code's table and accepted with chat/accept
Both chat questions also return the model's checked wording of the answer (Phase F3), next to
the code's answer.
"""

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.api.v1.auth import require_user
from app.api.v1.errors import error_responses
from app.api.v1.ownership import UserShops, get_user_shops
from app.models.user import User
from app.schemas.process_plan import (
    PlanApproveRequest,
    PlanCreateRequest,
    PlanDiscardRequest,
    PlanEditRequest,
    PlanNameRequest,
    PlanVersionSummary,
    ProcessPlanOut,
    ToolOptions,
)
from app.schemas.process_plan_chat import (
    ChatAccept,
    ChatAccepted,
    ChatAnswer,
    ChatAsk,
    ChatConverse,
    ChatConversed,
    ChatUnderstand,
    ChatUnderstood,
)
from app.services.assistant.core import Model
from app.services.process_plan.assistant import PlanAssistant, get_plan_assistant_model
from app.services.process_plan.chat_reading import Interpreter, get_plan_chat_interpreter
from app.services.process_plan.chat_service import PlanChatService
from app.services.process_plan.chat_wording import Worder, get_plan_chat_wording
from app.services.process_plan.plans import ProcessPlanService
from app.services.process_plan.repository import (
    ProcessPlanRepository,
    Sessions,
    get_process_plan_sessions,
)

router = APIRouter(prefix="/drawings/{drawing_id}/process-plan", tags=["process-plan"])


def get_process_plan_service(
    sessions: Sessions = Depends(get_process_plan_sessions),
) -> ProcessPlanService:
    return ProcessPlanService(ProcessPlanRepository(sessions))


@router.post(
    "",
    response_model=ProcessPlanOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404, 409),
    summary="Plan a new draft from the latest confirmed part model",
)
async def create_process_plan(
    drawing_id: uuid.UUID,
    request: PlanCreateRequest | None = None,
    service: ProcessPlanService = Depends(get_process_plan_service),
    user: User = Depends(require_user),
    mine: UserShops = Depends(get_user_shops),
) -> ProcessPlanOut:
    request = request or PlanCreateRequest()
    code = request.shop_code
    shop = await (mine.require(code) if code is not None else mine.mine())
    return await service.create(drawing_id, request.model_copy(update={"shop_code": shop}), user.name)


@router.get(
    "",
    response_model=ProcessPlanOut,
    responses=error_responses(404),
    summary="The latest plan version that is not discarded",
)
async def get_process_plan(
    drawing_id: uuid.UUID,
    service: ProcessPlanService = Depends(get_process_plan_service),
) -> ProcessPlanOut:
    return await service.get(drawing_id)


@router.get(
    "/versions",
    response_model=list[PlanVersionSummary],
    responses=error_responses(404),
    summary="Every plan version of the drawing",
)
async def list_process_plan_versions(
    drawing_id: uuid.UUID,
    service: ProcessPlanService = Depends(get_process_plan_service),
) -> list[PlanVersionSummary]:
    return await service.versions(drawing_id)


@router.get(
    "/versions/{version}",
    response_model=ProcessPlanOut,
    responses=error_responses(404),
    summary="One plan version",
)
async def get_process_plan_version(
    drawing_id: uuid.UUID,
    version: int,
    service: ProcessPlanService = Depends(get_process_plan_service),
) -> ProcessPlanOut:
    return await service.get_version(drawing_id, version)


@router.get(
    "/versions/{version}/steps/{step_key}/tool-options",
    response_model=ToolOptions,
    responses=error_responses(404),
    summary="The tools the plan's search finds for one step, best first",
)
async def get_step_tool_options(
    drawing_id: uuid.UUID,
    version: int,
    step_key: str,
    service: ProcessPlanService = Depends(get_process_plan_service),
) -> ToolOptions:
    return await service.tool_options(drawing_id, version, step_key)


@router.get(
    "/versions/{version}/pdf",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}, "description": "The process sheet (PDF)"},
        **error_responses(404, 409),
    },
    summary="The process sheet PDF of an approved version",
)
async def get_process_sheet(
    drawing_id: uuid.UUID,
    version: int,
    service: ProcessPlanService = Depends(get_process_plan_service),
) -> Response:
    file_name, pdf = await service.sheet(drawing_id, version)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{file_name}"'},
    )


@router.patch(
    "/versions/{version}/name",
    response_model=ProcessPlanOut,
    responses=error_responses(404),
    summary="Name a plan version, or remove its name (any status)",
)
async def rename_process_plan_version(
    drawing_id: uuid.UUID,
    version: int,
    request: PlanNameRequest,
    service: ProcessPlanService = Depends(get_process_plan_service),
) -> ProcessPlanOut:
    return await service.rename(drawing_id, version, request.name)


@router.patch(
    "",
    response_model=ProcessPlanOut,
    responses=error_responses(404, 409),
    summary="Edit the plan (an approved version: creates the next draft)",
)
async def edit_process_plan(
    drawing_id: uuid.UUID,
    request: PlanEditRequest,
    service: ProcessPlanService = Depends(get_process_plan_service),
    user: User = Depends(require_user),
) -> ProcessPlanOut:
    return await service.edit(drawing_id, request, user.name)


@router.post(
    "/approve",
    response_model=ProcessPlanOut,
    responses=error_responses(404, 409),
    summary="Approve the draft; every review item must be acknowledged",
)
async def approve_process_plan(
    drawing_id: uuid.UUID,
    request: PlanApproveRequest,
    service: ProcessPlanService = Depends(get_process_plan_service),
    user: User = Depends(require_user),
) -> ProcessPlanOut:
    return await service.approve(drawing_id, request, user.name)


@router.post(
    "/discard",
    response_model=ProcessPlanOut,
    responses=error_responses(404, 409),
    summary="Discard the draft (kept as discarded; its number is not reused)",
)
async def discard_process_plan(
    drawing_id: uuid.UUID,
    request: PlanDiscardRequest,
    service: ProcessPlanService = Depends(get_process_plan_service),
    user: User = Depends(require_user),
) -> ProcessPlanOut:
    return await service.discard(drawing_id, request, user.name)


def get_plan_chat_service(
    service: ProcessPlanService = Depends(get_process_plan_service),
    word: Worder = Depends(get_plan_chat_wording),
) -> PlanChatService:
    return PlanChatService(service, word)


@router.post(
    "/chat",
    response_model=ChatAnswer,
    responses=error_responses(404),
    summary="Ask a fixed question about a plan version (no change is made)",
)
async def ask_plan_chat(
    drawing_id: uuid.UUID,
    request: ChatAsk,
    service: PlanChatService = Depends(get_plan_chat_service),
) -> ChatAnswer:
    return await service.ask(drawing_id, request)


@router.post(
    "/chat/accept",
    response_model=ChatAccepted,
    responses=error_responses(404, 409),
    summary="Accept a chat proposal: every edit or none",
)
async def accept_plan_chat(
    drawing_id: uuid.UUID,
    request: ChatAccept,
    service: PlanChatService = Depends(get_plan_chat_service),
    user: User = Depends(require_user),
) -> ChatAccepted:
    return await service.accept(drawing_id, request, user.name)


@router.post(
    "/chat/understand",
    response_model=ChatUnderstood,
    responses=error_responses(404),
    summary="Read a message as one fixed question and answer it (no change is made)",
)
async def understand_plan_chat(
    drawing_id: uuid.UUID,
    request: ChatUnderstand,
    service: PlanChatService = Depends(get_plan_chat_service),
    interpret: Interpreter = Depends(get_plan_chat_interpreter),
) -> ChatUnderstood:
    return await service.understand(drawing_id, request, interpret)


def get_plan_assistant(
    service: ProcessPlanService = Depends(get_process_plan_service),
    model: Model = Depends(get_plan_assistant_model),
) -> PlanAssistant:
    return PlanAssistant(PlanChatService(service, None), model)


@router.post(
    "/chat/converse",
    response_model=ChatConversed,
    responses=error_responses(404),
    summary="A free message to the plan's assistant (no change is made)",
)
async def converse_plan_chat(
    drawing_id: uuid.UUID,
    request: ChatConverse,
    assistant: PlanAssistant = Depends(get_plan_assistant),
) -> ChatConversed:
    return await assistant.converse(drawing_id, request)
