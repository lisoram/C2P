"""
/api/v1/shops: Module 3. Step 1, what a shop owns; Step 2, what's free now.

GET    /shops                                   all shops (default first)
GET    /shops/default                           the shared DEV-SHARED shop
GET    /shops/{shop_code}/summary               counts, warnings, last availability update
GET    /shops/{shop_code}/tools                 owned tools (paginated)
PUT    /shops/{shop_code}/tools/{tool_code}     set the owned count (adds if new; code may have /)
DELETE /shops/{shop_code}/tools/{tool_code}     stop owning a tool
POST   /shops/{shop_code}/tools/bulk            set many owned counts, all-or-nothing
POST   /shops/{shop_code}/apply-kit             apply a starter kit (idempotent)
GET    /shops/{shop_code}/machines              owned machines
PUT    /shops/{shop_code}/machines/{code}       set the owned count (adds if new)
DELETE /shops/{shop_code}/machines/{code}       stop owning a machine
POST   /shops/{shop_code}/machines/custom       add a machine that isn't in the catalogue
PATCH  /shops/{shop_code}/availability           Step 2: set free counts, all-or-nothing
POST   /shops/{shop_code}/availability/reset     Step 2: everything is free
GET    /shops/{shop_code}/warnings              inserts without holders, tools without machines
GET    /shops/{shop_code}/events                change log, newest first
"""

from fastapi import APIRouter, Body, Depends, Query, Response

from app.api.v1.errors import error_responses
from app.schemas.shop import (
    ANONYMOUS,
    ApplyKitRequest,
    ApplyKitResult,
    AvailabilityPatch,
    AvailabilityReset,
    AvailabilityResult,
    BulkRequest,
    BulkResult,
    CustomMachineRequest,
    InventoryEvent,
    MachinePut,
    OwnedMachine,
    OwnedMachineWrite,
    OwnedToolPage,
    OwnedToolWrite,
    ShopOut,
    ShopSummary,
    ShopWarning,
    ToolPut,
)
from app.services.shop.availability import AvailabilityService
from app.services.shop.common import Sessions, get_tooling_sessions
from app.services.shop.inventory import MACHINE, TOOL, InventoryService

router = APIRouter(prefix="/shops", tags=["shops"])

# same rule as `updated_by` in bodies (R11): 1-50 characters, not blank, trimmed
UPDATED_BY = Query(
    None,
    min_length=1,
    max_length=50,
    pattern=r"\S",
    description="Who made the change (default anonymous)",
)


def get_inventory_service(sessions: Sessions = Depends(get_tooling_sessions)) -> InventoryService:
    return InventoryService(sessions)


def get_availability_service(
    sessions: Sessions = Depends(get_tooling_sessions),
) -> AvailabilityService:
    return AvailabilityService(sessions)


def _author(updated_by: str | None) -> str:
    return (updated_by or "").strip() or ANONYMOUS


@router.get("", response_model=list[ShopOut], summary="All shops, default first")
async def list_shops(service: InventoryService = Depends(get_inventory_service)):
    return await service.list_shops()


@router.get(
    "/default",
    response_model=ShopOut,
    responses=error_responses(404),
    summary="The default (shared) shop",
)
async def default_shop(service: InventoryService = Depends(get_inventory_service)):
    return await service.default_shop()


@router.get(
    "/{shop_code}/summary",
    response_model=ShopSummary,
    responses=error_responses(404),
    summary="What the shop owns, what's free, warnings and the last availability update",
)
async def summary(shop_code: str, service: InventoryService = Depends(get_inventory_service)):
    return await service.summary(shop_code)


# ── tools ────────────────────────────────────────────────────────────────────
@router.get(
    "/{shop_code}/tools",
    response_model=OwnedToolPage,
    responses=error_responses(404),
    summary="Tools the shop owns",
)
async def owned_tools(
    shop_code: str,
    category: str | None = None,
    tool_type: str | None = None,
    q: str | None = Query(None, max_length=100, description="Text in the tool code or name"),
    only_available: bool = Query(False, description="Only tools with at least one free"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    service: InventoryService = Depends(get_inventory_service),
):
    return await service.owned_tools(
        shop_code,
        category=category,
        tool_type=tool_type,
        q=q,
        only_available=only_available,
        page=page,
        page_size=page_size,
    )


@router.put(
    "/{shop_code}/tools/{tool_code:path}",
    response_model=OwnedToolWrite,
    responses=error_responses(404, 409),
    summary="Set how many of a tool the shop owns (adds it if new)",
)
async def put_tool(
    shop_code: str,
    tool_code: str,
    body: ToolPut,
    service: InventoryService = Depends(get_inventory_service),
):
    fields = {k: getattr(body, k) for k in TOOL.fields if k in body.model_fields_set}
    return await service.put_tool(shop_code, tool_code, body.qty_owned, fields, body.author)


@router.delete(
    "/{shop_code}/tools/{tool_code:path}",
    status_code=204,
    response_class=Response,
    responses=error_responses(404, 409),
    summary="Stop owning a tool",
)
async def delete_tool(
    shop_code: str,
    tool_code: str,
    updated_by: str | None = UPDATED_BY,
    service: InventoryService = Depends(get_inventory_service),
):
    await service.remove(TOOL, shop_code, tool_code, _author(updated_by))
    return Response(status_code=204)


@router.post(
    "/{shop_code}/tools/bulk",
    response_model=BulkResult,
    responses=error_responses(404, 409),
    summary="Set many owned counts at once; one invalid item means nothing is saved",
)
async def bulk_tools(
    shop_code: str, body: BulkRequest, service: InventoryService = Depends(get_inventory_service)
):
    return await service.bulk_tools(shop_code, body.items, body.author)


@router.post(
    "/{shop_code}/apply-kit",
    response_model=ApplyKitResult,
    responses=error_responses(404, 409),
    summary="Apply a starter kit (owned = max(existing, kit qty); repeat-safe)",
)
async def apply_kit(
    shop_code: str,
    body: ApplyKitRequest,
    service: InventoryService = Depends(get_inventory_service),
):
    return await service.apply_kit(shop_code, body.kit_code, body.author)


# ── machines ─────────────────────────────────────────────────────────────────
@router.get(
    "/{shop_code}/machines",
    response_model=list[OwnedMachine],
    responses=error_responses(404),
    summary="Machines the shop owns",
)
async def owned_machines(
    shop_code: str, service: InventoryService = Depends(get_inventory_service)
):
    return await service.owned_machines(shop_code)


@router.post(
    "/{shop_code}/machines/custom",
    response_model=OwnedMachineWrite,
    status_code=201,
    responses=error_responses(404, 409),
    summary="Add a machine that isn't in the catalogue (specs not verified)",
)
async def add_custom_machine(
    shop_code: str,
    body: CustomMachineRequest,
    service: InventoryService = Depends(get_inventory_service),
):
    return await service.add_custom_machine(shop_code, body)


@router.put(
    "/{shop_code}/machines/{machine_code}",
    response_model=OwnedMachineWrite,
    responses=error_responses(404, 409),
    summary="Set how many of a machine the shop owns (adds it if new)",
)
async def put_machine(
    shop_code: str,
    machine_code: str,
    body: MachinePut,
    service: InventoryService = Depends(get_inventory_service),
):
    fields = {k: getattr(body, k) for k in MACHINE.fields if k in body.model_fields_set}
    return await service.put_machine(shop_code, machine_code, body.qty_owned, fields, body.author)


@router.delete(
    "/{shop_code}/machines/{machine_code}",
    status_code=204,
    response_class=Response,
    responses=error_responses(404, 409),
    summary="Stop owning a machine",
)
async def delete_machine(
    shop_code: str,
    machine_code: str,
    updated_by: str | None = UPDATED_BY,
    service: InventoryService = Depends(get_inventory_service),
):
    await service.remove(MACHINE, shop_code, machine_code, _author(updated_by))
    return Response(status_code=204)


# ── Step 2: free now ─────────────────────────────────────────────────────────
@router.patch(
    "/{shop_code}/availability",
    response_model=AvailabilityResult,
    responses=error_responses(404, 409),
    summary="Set how many of each owned item are free now; one bad row means nothing is saved",
)
async def patch_availability(
    shop_code: str,
    body: AvailabilityPatch,
    service: AvailabilityService = Depends(get_availability_service),
):
    return await service.patch(shop_code, body)


@router.post(
    "/{shop_code}/availability/reset",
    response_model=AvailabilityResult,
    responses=error_responses(404, 409),
    summary="Mark everything free (free = owned, no reasons)",
)
async def reset_availability(
    shop_code: str,
    body: AvailabilityReset | None = Body(None),
    service: AvailabilityService = Depends(get_availability_service),
):
    return await service.reset(shop_code, body.author if body else ANONYMOUS)


# ── warnings and history ─────────────────────────────────────────────────────
@router.get(
    "/{shop_code}/warnings",
    response_model=list[ShopWarning],
    responses=error_responses(404),
    summary="Inserts without a holder, holders without inserts, tools without a machine",
)
async def warnings(shop_code: str, service: InventoryService = Depends(get_inventory_service)):
    return await service.warnings(shop_code)


@router.get(
    "/{shop_code}/events",
    response_model=list[InventoryEvent],
    responses=error_responses(404),
    summary="Change log, newest first",
)
async def events(
    shop_code: str,
    limit: int = Query(50, ge=1, le=200),
    service: InventoryService = Depends(get_inventory_service),
):
    return await service.events(shop_code, limit)
