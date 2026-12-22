"""
Module 4, Phase A: the operations for a drawing's confirmed part model.

No endpoint yet (later phases add the API); errors are AppErrors so the endpoint can pass
them on in the standard envelope.
"""

import uuid

from app.core.errors import AppError
from app.schemas.part_model import PartFeatures
from app.schemas.process_plan import OperationsResult
from app.services.process_plan.operations import part_operations
from app.services.process_plan.repository import ProcessPlanRepository


async def operations_for_drawing(
    repo: ProcessPlanRepository, drawing_id: uuid.UUID
) -> OperationsResult:
    row = await repo.latest_confirmed_part_model(drawing_id)
    if row is None:
        if await repo.has_part_model(drawing_id):
            raise AppError(
                409,
                "PART_MODEL_NOT_CONFIRMED",
                "The drawing's part model is not confirmed; confirm it before planning.",
                {"drawing_id": str(drawing_id)},
            )
        raise AppError(
            404,
            "PART_MODEL_NOT_FOUND",
            "The drawing has no part model yet.",
            {"drawing_id": str(drawing_id)},
        )
    part = PartFeatures.model_validate(row.features_json)
    book = await repo.rulebook()
    material = await repo.material(part.material.material_code)
    return part_operations(
        part, book, material, part_model_id=row.id, part_model_version=row.version
    )
