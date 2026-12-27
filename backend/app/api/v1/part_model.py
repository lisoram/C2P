"""
/api/v1/drawings/{id}/part-model: the part model (features + stock) of a verified drawing.

POST  .../part-model                    generate a new version (synchronous, up to 180 s;
                                        409 while another generation for it is running)
GET   .../part-model                    the latest version, its gate issues and the
                                        features generation rejected
PATCH .../part-model                    edit the draft (JSON Patch on material,
                                        bounding_box, features, stock)
POST  .../part-model/stock-suggestion   suggest stock from the catalogue (stored if found)
POST  .../part-model/assistant  a message -> an answer, perhaps a proposal (never writes)
POST  .../part-model/confirm            check the gate and confirm (409 lists every issue;
                                        idempotent)
GET   /stock                            the stock catalogue
GET   /part-model/vocabulary            feature types (names, params, rotational), faces and
                                        tooling materials, for the review screen's pickers
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.auth import require_user
from app.api.v1.errors import error_responses
from app.models.user import User
from app.schemas.assistant import PartAssistantReply, PartAssistantRequest
from app.schemas.part_model import (
    GenerateRequest,
    PartModelConfirmRequest,
    PartModelGenerated,
    PartModelOut,
    PartModelPatchRequest,
    PartModelVocabulary,
    PartModelWithSuggestion,
    StockCatalogItemOut,
    StockSuggestionRequest,
)
from app.services.assistant.core import Model
from app.services.drawing_assistant.assistant import (
    answer_part_model,
    get_drawing_assistant_model,
)
from app.services.drawing_assistant.part_model import PartData
from app.services.part_model.repository import (
    PartModelRepository,
    Sessions,
    get_part_model_sessions,
)
from app.services.part_model.service import PartModelService, Structurer, get_structurer

router = APIRouter(prefix="/drawings/{drawing_id}/part-model", tags=["part-model"])
stock_router = APIRouter(prefix="/stock", tags=["part-model"])
vocabulary_router = APIRouter(prefix="/part-model", tags=["part-model"])


def get_part_model_service(
    sessions: Sessions = Depends(get_part_model_sessions),
) -> PartModelService:
    return PartModelService(PartModelRepository(sessions))


@router.post(
    "",
    response_model=PartModelGenerated,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(404, 409, 503),
    summary="Generate a new part model version from the confirmed verification",
)
async def generate_part_model(
    drawing_id: uuid.UUID,
    request: GenerateRequest | None = None,
    service: PartModelService = Depends(get_part_model_service),
    structurer: Structurer = Depends(get_structurer),
) -> PartModelGenerated:
    return await service.generate(drawing_id, request or GenerateRequest(), structurer)


@router.get(
    "",
    response_model=PartModelOut,
    responses=error_responses(404),
    summary="The latest part model version with its confirm-gate issues",
)
async def get_part_model(
    drawing_id: uuid.UUID,
    service: PartModelService = Depends(get_part_model_service),
) -> PartModelOut:
    return await service.get(drawing_id)


@router.patch(
    "",
    response_model=PartModelOut,
    responses=error_responses(404, 409),
    summary="Edit the draft with JSON Patch operations",
)
async def patch_part_model(
    drawing_id: uuid.UUID,
    request: PartModelPatchRequest,
    service: PartModelService = Depends(get_part_model_service),
) -> PartModelOut:
    return await service.patch(drawing_id, request)


@router.post(
    "/stock-suggestion",
    response_model=PartModelWithSuggestion,
    responses=error_responses(404, 409),
    summary="Suggest stock from the catalogue; a suggestion found becomes the stock",
)
async def suggest_part_model_stock(
    drawing_id: uuid.UUID,
    request: StockSuggestionRequest | None = None,
    service: PartModelService = Depends(get_part_model_service),
) -> PartModelWithSuggestion:
    return await service.suggest_stock(drawing_id, request or StockSuggestionRequest())


@router.post(
    "/assistant",
    response_model=PartAssistantReply,
    responses=error_responses(404, 409),
    summary="Ask the assistant about the part model (writes nothing)",
)
async def ask_part_model_assistant(
    drawing_id: uuid.UUID,
    request: PartAssistantRequest,
    service: PartModelService = Depends(get_part_model_service),
    model: Model = Depends(get_drawing_assistant_model),
) -> PartAssistantReply:
    data = PartData(**await service.assistant_data(drawing_id, request.version, request.revision))
    return await answer_part_model(model, drawing_id, data, request)


@router.post(
    "/confirm",
    response_model=PartModelOut,
    responses=error_responses(404, 409),
    summary="Confirm the part model (409 lists every unmet condition)",
)
async def confirm_part_model(
    drawing_id: uuid.UUID,
    request: PartModelConfirmRequest | None = None,
    service: PartModelService = Depends(get_part_model_service),
    user: User = Depends(require_user),
) -> PartModelOut:
    return await service.confirm(
        drawing_id, request or PartModelConfirmRequest(), user.name
    )


@stock_router.get(
    "", response_model=list[StockCatalogItemOut], summary="The stock catalogue (sizes in mm)"
)
async def list_stock(
    material_code: str | None = Query(None, description="Tooling material code"),
    shape: Literal["block", "plate", "round_bar"] | None = None,
    service: PartModelService = Depends(get_part_model_service),
) -> list[StockCatalogItemOut]:
    return await service.list_stock(material_code, shape)


@vocabulary_router.get(
    "/vocabulary",
    response_model=PartModelVocabulary,
    summary="Feature types, faces and tooling materials for the review screen",
)
async def part_model_vocabulary(
    service: PartModelService = Depends(get_part_model_service),
) -> PartModelVocabulary:
    return await service.vocabulary()
