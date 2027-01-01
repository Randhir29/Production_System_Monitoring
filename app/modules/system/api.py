"""Health, client config and metrics (agent.md 14.5, 17.4, 16.1)."""

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.core.config import Settings
from app.core.metrics import render_metrics
from app.core.migrations import is_current
from app.core.redis import Redis
from app.modules.auth.deps import get_redis, get_session, get_settings_dep

router = APIRouter(tags=["system"])
metrics_router = APIRouter(tags=["system"])


class ClientConfig(BaseModel):
    auth_mode: str
    sentry_dsn: str | None
    version: str


class Ready(BaseModel):
    status: str
    redis: str


@router.get("/health/live", summary="The process answers (17.4)")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/health/ready", response_model=Ready, summary="PostgreSQL answers and the migration is current (17.4)"
)
async def ready(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
) -> Ready:
    """Redis down is ready but degraded. Plants are not part of it. Errors: 503 SERVICE_BUSY."""
    from app.core.errors import service_busy

    try:
        await session.execute(text("SELECT 1"))
        current = await is_current(request.app.state.engine)
    except Exception as exc:  # database unreachable
        raise service_busy() from exc
    if not current:
        raise service_busy()
    redis_state = "down"
    if redis is not None:
        try:
            await redis.ping()
            redis_state = "ok"
        except Exception:  # Redis down is reported, not fatal
            redis_state = "down"
    return Ready(status="ok" if redis_state == "ok" else "degraded", redis=redis_state)


@router.get("/meta/client-config", response_model=ClientConfig, summary="Auth mode label, version (14.5)")
async def client_config(settings: Settings = Depends(get_settings_dep)) -> ClientConfig:
    return ClientConfig(auth_mode=settings.auth_mode, sentry_dsn=None, version=__version__)


@metrics_router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(render_metrics(), media_type="text/plain; version=0.0.4")
