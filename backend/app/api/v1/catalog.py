"""
/api/v1/catalog: the read-only tooling catalogue (Module 3).

GET /catalog/tool-categories            category tree with tool-type counts
GET /catalog/tools                      paginated search (generic tools by default)
GET /catalog/tools/{tool_code}          full detail, suitability, operations, partners
GET /catalog/machine-types              machine types with their operations
GET /catalog/machines?machine_type=     machine catalogue
GET /catalog/starter-kits[/{kit_code}]  starter kits and their items
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.api.v1.errors import error_responses
from app.api.v1.ownership import UserShops, get_user_shops
from app.schemas.catalog import (
    MachineOut,
    MachineTypeOut,
    StarterKitDetail,
    StarterKitSummary,
    ToolCategory,
    ToolDetail,
    ToolPage,
)
from app.services.shop.catalog import CatalogService, ToolFilters
from app.services.shop.common import Sessions, get_tooling_sessions

router = APIRouter(prefix="/catalog", tags=["catalog"])


def get_catalog_service(sessions: Sessions = Depends(get_tooling_sessions)) -> CatalogService:
    return CatalogService(sessions)


@router.get("/tool-categories", response_model=list[ToolCategory],
            summary="Tool categories and types, with generic / vendor counts")
async def tool_categories(service: CatalogService = Depends(get_catalog_service)):
    return await service.tool_categories()


@router.get("/tools", response_model=ToolPage, responses=error_responses(404),
            summary="Search the tool catalogue (Sandvik hidden unless origin=vendor or all)")
async def search_tools(
    category: str | None = None,
    tool_type: str | None = None,
    origin: Literal["generic_standard", "vendor", "all"] = "generic_standard",
    dc_min: float | None = Query(None, ge=0, description="Cutting diameter from (mm)"),
    dc_max: float | None = Query(None, ge=0, description="Cutting diameter to (mm)"),
    thread: str | None = Query(None, description="Thread designation, e.g. M8"),
    iso_group: Literal["P", "M", "K", "N", "S", "H"] | None = Query(
        None, description="Only tools rated first or good choice for this ISO 513 group"),
    q: str | None = Query(None, max_length=100,
                          description="Text in the tool code, name or vendor ordering code"),
    shop_code: str | None = Query(None, description="Your shop, for owned_qty (if omitted: your shop)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    service: CatalogService = Depends(get_catalog_service),
    mine: UserShops = Depends(get_user_shops),
):
    filters = ToolFilters(category=category, tool_type=tool_type, origin=origin, dc_min=dc_min,
                          dc_max=dc_max, thread=thread, iso_group=iso_group, q=q)
    shop = await (mine.require(shop_code) if shop_code is not None else mine.mine())
    return await service.search_tools(filters, shop, page, page_size)


@router.get("/tools/{tool_code:path}", response_model=ToolDetail, responses=error_responses(404),
            summary="One tool: all columns, suitability, operations, compatible partners")
async def tool_detail(tool_code: str, service: CatalogService = Depends(get_catalog_service)):
    return await service.tool_detail(tool_code)


@router.get("/machine-types", response_model=list[MachineTypeOut],
            summary="Machine types and the operations each can do")
async def machine_types(service: CatalogService = Depends(get_catalog_service)):
    return await service.machine_types()


@router.get("/machines", response_model=list[MachineOut], summary="Machine catalogue, and the machines you entered yourself")
async def machines(machine_type: str | None = None,
                   service: CatalogService = Depends(get_catalog_service),
                   mine: UserShops = Depends(get_user_shops)):
    return await service.machines(machine_type, await mine.mine())


@router.get("/starter-kits", response_model=list[StarterKitSummary], summary="Starter kits")
async def starter_kits(service: CatalogService = Depends(get_catalog_service)):
    return await service.starter_kits()


@router.get("/starter-kits/{kit_code}", response_model=StarterKitDetail,
            responses=error_responses(404), summary="One starter kit with its tools and machines")
async def starter_kit(kit_code: str, service: CatalogService = Depends(get_catalog_service)):
    return await service.starter_kit(kit_code)
