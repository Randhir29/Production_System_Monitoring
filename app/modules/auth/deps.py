"""FastAPI dependencies shared by every module: session, Redis, current principal, permission checks."""

from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import forbidden, unauthenticated
from app.core.logging import user_id_var
from app.core.redis import Redis
from app.core.security import decode_access_token
from app.modules.auth.service import Principal, authenticate_access


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async for session in session_scope(request.app.state.sessionmaker):
        yield session


def get_redis(request: Request) -> Redis | None:
    """None when Redis is not reachable at start; callers fall back to the database."""
    redis: Redis | None = request.app.state.redis
    return redis


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def current_principal(
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
    settings: Settings = Depends(get_settings_dep),
) -> Principal:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthenticated()
    claims = decode_access_token(settings.jwt_secret_key.get_secret_value(), token)
    principal = await authenticate_access(session, redis, claims)
    user_id_var.set(principal.user_id)
    return principal


def require_permission(*codes: str) -> Callable[..., Awaitable[Principal]]:
    """The caller must hold at least one of the permissions (agent.md 13.6 rule 9)."""

    async def dependency(principal: Principal = Depends(current_principal)) -> Principal:
        if not principal.permissions.intersection(codes):
            raise forbidden()
        return principal

    return dependency
