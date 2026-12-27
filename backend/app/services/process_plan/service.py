"""
Module 4: the operations for a drawing's confirmed part model (Phase A); the same with every
step sized, matched to a tool and given its status in a shop (Phase B), then placed in setups
and numbered (Phase C). Saving, editing and approving the plan: plans.py (Phase D).

Errors are AppErrors, so the endpoints pass them on in the standard envelope.
"""

import uuid

from app.core.errors import AppError
from app.schemas.part_model import PartFeatures, Stock
from app.schemas.process_plan import OperationsResult
from app.services.process_plan.hardness import apply_hardness
from app.services.process_plan.lathe import merge_lathe_predrills
from app.services.process_plan.operations import part_operations
from app.services.process_plan.repository import ProcessPlanRepository
from app.services.process_plan.sequencing import sequence_plan
from app.services.process_plan.tooling import match_tools


async def _confirmed_part(repo: ProcessPlanRepository, drawing_id: uuid.UUID):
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
    return row, PartFeatures.model_validate(row.features_json)


async def operations_for_drawing(
    repo: ProcessPlanRepository, drawing_id: uuid.UUID
) -> OperationsResult:
    row, part = await _confirmed_part(repo, drawing_id)
    book = await repo.rulebook()
    material, warnings = apply_hardness(
        await repo.material(part.material.material_code), part.material.heat_treatment
    )
    result = part_operations(
        part, book, material, part_model_id=row.id, part_model_version=row.version
    )
    return result.model_copy(update={"warnings": [*result.warnings, *warnings]})


async def plan_for_drawing(
    repo: ProcessPlanRepository, drawing_id: uuid.UUID, shop_code: str | None = None
) -> OperationsResult:
    """Phases A, B and C in one shop (default: the shop marked is_default)."""
    return (await plan_with_part(repo, drawing_id, shop_code))[1]


async def plan_with_part(
    repo: ProcessPlanRepository, drawing_id: uuid.UUID, shop_code: str | None = None
) -> tuple[PartFeatures, OperationsResult]:
    """plan_for_drawing, with the part model it planned from."""
    row, part = await _confirmed_part(repo, drawing_id)
    if shop_code is None:
        shop_code = await repo.default_shop()
        if shop_code is None:
            raise AppError(409, "NO_DEFAULT_SHOP", "No shop is marked as the default.", {})
    elif not await repo.shop_exists(shop_code):
        raise AppError(404, "SHOP_NOT_FOUND", "No such shop.", {"shop_code": shop_code})
    book = await repo.rulebook()
    material, warnings = apply_hardness(
        await repo.material(part.material.material_code), part.material.heat_treatment
    )
    result = part_operations(
        part, book, material, part_model_id=row.id, part_model_version=row.version
    )
    result = merge_lathe_predrills(result, part, book, material)  # B2: one drill per end
    matched = await match_tools(
        result,
        part,
        book,
        material,
        repo.shop_tools(shop_code),
        availability_as_of=await repo.availability_as_of(shop_code),
    )
    # after match_tools, which writes the plan's machine warnings
    matched = matched.model_copy(update={"warnings": [*warnings, *matched.warnings]})
    stock = Stock.model_validate(row.stock_json) if row.stock_json else None
    return part, sequence_plan(matched, part, stock)
