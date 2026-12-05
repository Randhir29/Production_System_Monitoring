"""Clean typed API mounted at ``API_V1_PREFIX`` (agent.md §6)."""

from fastapi import APIRouter

from app.api.deps import ReadAccess
from app.api.v1 import auth, health, meta, plants, reports, scales, tables
from app.schemas.errors import SERVICE_BUSY_RESPONSES

router = APIRouter()
router.include_router(health.router)
router.include_router(auth.router, responses=SERVICE_BUSY_RESPONSES)
for guarded in (plants, meta, scales, tables):
    # meta serves static data only (no central DB), so it cannot answer SERVICE_BUSY
    busy = None if guarded is meta else SERVICE_BUSY_RESPONSES
    router.include_router(guarded.router, dependencies=[ReadAccess], responses=busy)
router.include_router(reports.router, responses=SERVICE_BUSY_RESPONSES)  # per-route guards (E27: API key)

__all__ = ["router"]
