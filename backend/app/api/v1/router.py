"""
Mounts all v1 sub-routers under /api/v1/. All of them are behind the login (guard.py),
and anything under a drawing is its owner's only (ownership.py).
"""

from fastapi import APIRouter, Depends

from app.api.v1 import (
    auth,
    catalog,
    drawings,
    health,
    part_model,
    preview,
    process_plan,
    projects,
    shop_check,
    shops,
    upload_config,
    verification,
)
from app.api.v1.errors import error_responses
from app.api.v1.guard import guard
from app.api.v1.ownership import own_resources

# "default" documents the error envelope for any other failure; 422 replaces
# FastAPI's own validation-error shape, which main.py never returns.
router = APIRouter(
    prefix="/api/v1", responses=error_responses("default"), dependencies=[Depends(guard), Depends(own_resources)]
)
router.include_router(auth.public_router)
router.include_router(auth.router)
router.include_router(health.router)
router.include_router(upload_config.router)
router.include_router(projects.router, responses=error_responses(422))
router.include_router(drawings.router, responses=error_responses(422))
router.include_router(preview.router, responses=error_responses(422))
router.include_router(verification.router, responses=error_responses(422))
router.include_router(verification.list_router)
router.include_router(catalog.router, responses=error_responses(422))
router.include_router(shops.router, responses=error_responses(422))
router.include_router(part_model.router, responses=error_responses(422))
router.include_router(part_model.stock_router, responses=error_responses(422))
router.include_router(part_model.vocabulary_router)
router.include_router(process_plan.router, responses=error_responses(422))
router.include_router(shop_check.router, responses=error_responses(422))
