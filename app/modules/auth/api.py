"""Auth and admin user/role endpoints (agent.md 14.5, 13)."""

from argon2 import PasswordHasher
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.redis import Redis
from app.modules.auth import service
from app.modules.auth.deps import (
    current_principal,
    get_redis,
    get_session,
    get_settings_dep,
    require_permission,
)
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    LookupOut,
    MenusPut,
    MeResponse,
    PermissionsPut,
    ResetPassword,
    RoleOut,
    RolesPut,
    ScopesPut,
    TokenResponse,
    UserCreate,
    UserOut,
    UserPage,
    UserPatch,
)
from app.modules.auth.service import Principal, Tokens

REFRESH_COOKIE = "prodash_refresh"
auth_router = APIRouter(prefix="/auth", tags=["auth"])
admin_router = APIRouter(prefix="/admin", tags=["admin: users and roles"])

USER_ADMIN = require_permission("user.manage_all", "user.manage_plant")


def client_ip(request: Request, trusted: list[str]) -> str | None:
    """X-Forwarded-For is used only when the direct sender is a trusted proxy (agent.md 17.5)."""
    peer = request.client.host if request.client else None
    forwarded = request.headers.get("x-forwarded-for")
    if peer and forwarded and peer in trusted:
        return forwarded.split(",")[0].strip()
    return peer


def _set_cookie(response: Response, settings: Settings, value: str, max_age: int) -> None:
    response.set_cookie(
        REFRESH_COOKIE, value, max_age=max_age, httponly=True, secure=settings.secure_cookies,
        samesite="strict", path="/api/v1/auth",
    )  # fmt: skip


def _token_response(response: Response, settings: Settings, tokens: Tokens) -> TokenResponse:
    _set_cookie(response, settings, tokens.refresh_token, 24 * 3600)
    return TokenResponse(access_token=tokens.access_token, expires_in=tokens.expires_in)


def _hasher(request: Request) -> PasswordHasher:
    hasher: PasswordHasher = request.app.state.hasher
    return hasher


@auth_router.post("/login", response_model=TokenResponse, summary="Log in (13.2)")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
    settings: Settings = Depends(get_settings_dep),
) -> TokenResponse:
    """Rule 13.2. Errors: 401 INVALID_CREDENTIALS, 429 TOO_MANY_ATTEMPTS, 503 AUTH_SERVICE_UNAVAILABLE."""
    ip = client_ip(request, settings.tech.trusted_proxies)
    tokens = await service.login(
        session,
        redis,
        settings,
        _hasher(request),
        request.app.state.dummy_hash,
        body.ads_id,
        body.password,
        ip,
    )
    return _token_response(response, settings, tokens)


@auth_router.post("/refresh", response_model=TokenResponse, summary="Rotate the refresh token (13.3)")
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> TokenResponse:
    """Rule 13.3. Errors: 401 UNAUTHENTICATED, 401 SESSION_EXPIRED."""
    from app.core.errors import unauthenticated

    value = request.cookies.get(REFRESH_COOKIE)
    if not value:
        raise unauthenticated()
    return _token_response(response, settings, await service.refresh(session, settings, value))


@auth_router.post("/logout", status_code=204, summary="End the session (13.3)")
async def logout(
    request: Request, response: Response, session: AsyncSession = Depends(get_session)
) -> Response:
    await service.logout(session, request.cookies.get(REFRESH_COOKIE))
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    response.status_code = 204
    return response


@auth_router.get("/me", response_model=MeResponse, summary="User, permissions, scopes and menus (13.7)")
async def me(
    principal: Principal = Depends(current_principal), session: AsyncSession = Depends(get_session)
) -> MeResponse:
    return await service.me(session, principal)


@auth_router.post("/change-password", status_code=204, summary="Change own password, local mode only (13.3)")
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    response: Response,
    principal: Principal = Depends(current_principal),
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """Errors: 401 INVALID_CREDENTIALS (wrong current password), 403 FORBIDDEN, 422 VALIDATION_ERROR."""
    await service.change_password(
        session, redis, settings, _hasher(request), principal, body.current_password, body.new_password
    )
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    response.status_code = 204
    return response


# ------------------------------------------------------------------ /admin/users


@admin_router.get("/users", response_model=UserPage, summary="List users (13.4, 13.6 rules 4 and 8)")
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: str | None = Query(None, max_length=100),
    sort: str = Query("ads_id", pattern="^-?(ads_id|full_name|user_id)$"),
    principal: Principal = Depends(USER_ADMIN),
    session: AsyncSession = Depends(get_session),
) -> UserPage:
    return await service.list_users(session, principal, page, page_size, search, sort)


@admin_router.get(
    "/users/lookup", response_model=LookupOut, summary="Find a user by exact ADS ID (13.6 rule 5)"
)
async def lookup_user(
    ads_id: str = Query(..., min_length=1, max_length=100),
    principal: Principal = Depends(require_permission("user.manage_plant")),
    session: AsyncSession = Depends(get_session),
) -> LookupOut:
    return await service.lookup_user(session, principal, ads_id)


@admin_router.get("/users/{user_id}", response_model=UserOut, summary="One user")
async def get_user(
    user_id: int, principal: Principal = Depends(USER_ADMIN), session: AsyncSession = Depends(get_session)
) -> UserOut:
    return await service.get_user_out(session, principal, user_id)


@admin_router.post("/users", response_model=UserOut, status_code=201, summary="Create a user (13.1, 13.6)")
async def create_user(
    body: UserCreate,
    request: Request,
    principal: Principal = Depends(USER_ADMIN),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> UserOut:
    """Errors: 403 FORBIDDEN (rules 1, 4), 409 CONFLICT (ADS ID exists), 422 VALIDATION_ERROR (rule 6)."""
    return await service.create_user(session, settings, _hasher(request), principal, body)


@admin_router.patch(
    "/users/{user_id}", response_model=UserOut, summary="Edit or disable a user (13.6 rules 1, 2)"
)
async def patch_user(
    user_id: int,
    body: UserPatch,
    principal: Principal = Depends(USER_ADMIN),
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
) -> UserOut:
    return await service.patch_user(session, redis, principal, user_id, body)


@admin_router.delete("/users/{user_id}", status_code=204, summary="Delete a user, soft (13.6 rules 1, 2)")
async def delete_user(
    user_id: int,
    principal: Principal = Depends(USER_ADMIN),
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
) -> Response:
    await service.delete_user(session, redis, principal, user_id)
    return Response(status_code=204)


@admin_router.put("/users/{user_id}/roles", response_model=UserOut, summary="Set roles (13.6 rules 1-4, 6)")
async def put_roles(
    user_id: int,
    body: RolesPut,
    principal: Principal = Depends(USER_ADMIN),
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
) -> UserOut:
    return await service.put_roles(session, redis, principal, user_id, body.roles)


@admin_router.put(
    "/users/{user_id}/scopes", response_model=UserOut, summary="Set scopes (13.6 rules 3, 4, 6)"
)
async def put_scopes(
    user_id: int,
    body: ScopesPut,
    principal: Principal = Depends(USER_ADMIN),
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
) -> UserOut:
    return await service.put_scopes(session, redis, principal, user_id, body.scopes)


@admin_router.post(
    "/users/{user_id}/reset-password", status_code=204, summary="Reset a password, local mode only"
)
async def reset_password(
    user_id: int,
    body: ResetPassword,
    request: Request,
    principal: Principal = Depends(USER_ADMIN),
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    await service.reset_password(
        session, redis, settings, _hasher(request), principal, user_id, body.new_password
    )
    return Response(status_code=204)


# ------------------------------------------------------------------ /admin/roles


@admin_router.get("/roles", response_model=list[RoleOut], summary="Roles with permissions and menus")
async def list_roles(
    _: Principal = Depends(require_permission("role.manage")), session: AsyncSession = Depends(get_session)
) -> list[RoleOut]:
    return await service.list_roles(session)


@admin_router.put(
    "/roles/{role_code}/permissions",
    response_model=RoleOut,
    summary="Set role permissions (13.6 rules 1, 11)",
)
async def put_role_permissions(
    role_code: str,
    body: PermissionsPut,
    principal: Principal = Depends(require_permission("role.manage")),
    session: AsyncSession = Depends(get_session),
    redis: Redis | None = Depends(get_redis),
) -> RoleOut:
    return await service.put_role_permissions(session, redis, principal, role_code, body.permissions)


@admin_router.put("/roles/{role_code}/menus", response_model=RoleOut, summary="Set role menus (13.7)")
async def put_role_menus(
    role_code: str,
    body: MenusPut,
    principal: Principal = Depends(require_permission("role.manage")),
    session: AsyncSession = Depends(get_session),
) -> RoleOut:
    return await service.put_role_menus(session, principal, role_code, body.menus)
