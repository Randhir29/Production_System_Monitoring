"""Login, tokens, authorisation snapshot, users, roles and scopes (agent.md 13)."""

import asyncio
import ipaddress
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from argon2 import PasswordHasher
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    auth_service_unavailable,
    conflict,
    forbidden,
    invalid_credentials,
    not_found,
    session_expired,
    too_many_attempts,
    unauthenticated,
    validation_error,
)
from app.core.metrics import CACHE_REQUESTS, LOGINS
from app.core.redis import Redis, RedisError, cache_delete, cache_get, cache_set, counter_get, counter_incr
from app.core.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    new_refresh_token,
    sha256_hex,
    verify_password,
)
from app.core.timeutils import utcnow
from app.modules.audit.service import write_audit
from app.modules.auth import queries, rules
from app.modules.auth.models import (
    LoginAttempt,
    Menu,
    Permission,
    RefreshToken,
    Role,
    RoleMenu,
    RolePermission,
    User,
)
from app.modules.auth.schemas import (
    LookupOut,
    MenuItem,
    MeResponse,
    RoleOut,
    ScopeItem,
    UserCreate,
    UserOut,
    UserPage,
    UserPatch,
)
from app.modules.masters import service as masters

AUTHZ_TTL_SECONDS = 60
Mode = Literal["all", "plant"]
ScopeRow = tuple[str, str | None, str | None]


# ---------------------------------------------------------------- principal


@dataclass(frozen=True)
class Principal:
    user_id: int
    ads_id: str
    full_name: str | None
    email: str | None
    roles: tuple[str, ...]
    permissions: frozenset[str]
    plant_scopes: frozenset[str]
    zone_scopes: frozenset[str]
    sees_all_plants: bool
    session_id: uuid.UUID

    @property
    def may_assign_super_admin(self) -> bool:
        return "role.assign_super_admin" in self.permissions


def _authz_key(user_id: int) -> str:
    return f"authz:{user_id}"


async def _build_snapshot(session: AsyncSession, user: User) -> dict[str, Any]:
    roles = await queries.roles_of(session, user.user_id)
    scopes = await queries.scopes_of(session, user.user_id)
    levels = await queries.scope_levels_of_roles(session, roles)
    return {
        "ads_id": user.ads_id,
        "full_name": user.full_name,
        "email": user.email,
        "is_active": user.is_active and not user.is_deleted,
        "roles": roles,
        "permissions": sorted(await queries.permissions_of_roles(session, roles)),
        "plant_scopes": sorted(s.sap_id for s in scopes if s.sap_id),
        "zone_scopes": sorted(s.zone_code for s in scopes if s.zone_code),
        "sees_all_plants": "all" in levels,
    }


async def invalidate_users(redis: Redis | None, user_ids: list[int]) -> None:
    """Clear the cached authorisation of users after a change, so a new role works at once (13.3)."""
    if redis is None or not user_ids:
        return
    try:
        await cache_delete(redis, *[_authz_key(i) for i in user_ids])
    except (RedisError, OSError):
        return  # a missed delete ends after AUTHZ_TTL_SECONDS


async def load_principal(
    session: AsyncSession, redis: Redis | None, user_id: int, session_id: uuid.UUID
) -> Principal:
    snapshot: dict[str, Any] | None = None
    if redis is not None:
        try:
            snapshot = await cache_get(redis, _authz_key(user_id))
        except (RedisError, OSError):
            snapshot = None
    CACHE_REQUESTS.labels(result="hit" if snapshot else "miss").inc()
    if snapshot is None:
        user = await queries.get_user(session, user_id)
        if user is None:
            raise unauthenticated()
        snapshot = await _build_snapshot(session, user)
        if redis is not None:
            try:
                await cache_set(redis, _authz_key(user_id), snapshot, AUTHZ_TTL_SECONDS)
            except (RedisError, OSError):
                pass  # no cache this time
    if not snapshot["is_active"]:
        raise unauthenticated("User is disabled")
    return Principal(
        user_id=user_id,
        ads_id=snapshot["ads_id"],
        full_name=snapshot["full_name"],
        email=snapshot["email"],
        roles=tuple(snapshot["roles"]),
        permissions=frozenset(snapshot["permissions"]),
        plant_scopes=frozenset(snapshot["plant_scopes"]),
        zone_scopes=frozenset(snapshot["zone_scopes"]),
        sees_all_plants=snapshot["sees_all_plants"],
        session_id=session_id,
    )


async def authenticate_access(
    session: AsyncSession, redis: Redis | None, claims: dict[str, Any]
) -> Principal:
    user_id, session_id = int(claims["sub"]), uuid.UUID(claims["sid"])
    if not await queries.session_is_live(session, user_id, session_id, utcnow()):
        raise session_expired()
    return await load_principal(session, redis, user_id, session_id)


async def existing_role_codes(session: AsyncSession) -> set[str]:
    return await queries.existing_role_codes(session)


# ---------------------------------------------------------------- login and tokens


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_in: int


async def _auth_settings(session: AsyncSession) -> dict[str, int]:
    from app.modules.settings.service import get_int

    keys = (
        "auth.lockout_user_attempts",
        "auth.lockout_ip_attempts",
        "auth.lockout_minutes",
        "auth.access_token_minutes",
        "auth.session_hours",
        "auth.min_password_length",
    )
    return {k: await get_int(session, k) for k in keys}


def _parse_ip(raw: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(raw) if raw else None
    except ValueError:
        return None


async def _is_locked(
    session: AsyncSession, redis: Redis | None, ads_id: str, ip: str | None, cfg: dict[str, int]
) -> bool:
    user_limit, ip_limit = cfg["auth.lockout_user_attempts"], cfg["auth.lockout_ip_attempts"]
    if redis is not None:
        try:
            users = await counter_get(redis, f"login:fail:user:{ads_id}")
            ips = await counter_get(redis, f"login:fail:ip:{ip}") if ip else 0
            return users >= user_limit or ips >= ip_limit
        except (RedisError, OSError):
            pass  # Redis is down: count the login_attempts table instead (agent.md 13.2 step 2)
    since = utcnow() - timedelta(minutes=cfg["auth.lockout_minutes"])
    users = await queries.failures_since(session, ads_id=ads_id, client_ip=None, since=since)
    ips = await queries.failures_since(session, ads_id=None, client_ip=ip, since=since) if ip else 0
    return users >= user_limit or ips >= ip_limit


async def _count_failure(redis: Redis | None, ads_id: str, ip: str | None, minutes: int) -> None:
    if redis is None:
        return
    try:
        await counter_incr(redis, f"login:fail:user:{ads_id}", minutes * 60)
        if ip:
            await counter_incr(redis, f"login:fail:ip:{ip}", minutes * 60)
    except (RedisError, OSError):
        return  # login_attempts still records the failure


async def _record_attempt(
    session: AsyncSession, settings: Settings, ads_id: str, ip: str | None, ok: bool, reason: str | None
) -> None:
    session.add(
        LoginAttempt(
            ads_id=ads_id[:100],
            client_ip=_parse_ip(ip),
            auth_mode=settings.auth_mode,
            is_success=ok,
            failure_reason=reason,
        )
    )
    await session.flush()


def _issue_tokens(
    session: AsyncSession,
    settings: Settings,
    user_id: int,
    session_id: uuid.UUID,
    session_expires_at: datetime,
    access_minutes: int,
) -> Tokens:
    refresh_value = new_refresh_token()
    session.add(
        RefreshToken(
            issued_at=utcnow(),
            token_id=uuid.uuid4(),
            user_id=user_id,
            session_id=session_id,
            token_hash=sha256_hex(refresh_value),
            session_expires_at=session_expires_at,
        )
    )
    access = create_access_token(
        settings.jwt_secret_key.get_secret_value(), user_id, session_id, timedelta(minutes=access_minutes)
    )
    return Tokens(access, refresh_value, access_minutes * 60)


async def login(
    session: AsyncSession,
    redis: Redis | None,
    settings: Settings,
    hasher: PasswordHasher,
    dummy_hash: str,
    ads_id_raw: str,
    password: str,
    client_ip: str | None,
) -> Tokens:
    ads_id = ads_id_raw.strip().lower()
    cfg = await _auth_settings(session)
    if await _is_locked(session, redis, ads_id, client_ip, cfg):
        LOGINS.labels(mode=settings.auth_mode, result="locked").inc()
        raise too_many_attempts()
    if settings.auth_mode == "ldap":
        raise auth_service_unavailable()  # LDAP login is delivered in P8 (agent.md 21)
    user = await queries.get_user_by_ads(session, ads_id)
    usable = user is not None and user.auth_source == "local" and user.is_active and not user.is_deleted
    stored = user.password_hash if user is not None and usable and user.password_hash else dummy_hash
    verified = await asyncio.to_thread(verify_password, hasher, stored, password)
    if not (usable and verified and user is not None and user.password_hash):
        reason = (
            "unknown user" if user is None else ("disabled or deleted" if not usable else "wrong password")
        )
        await _record_attempt(session, settings, ads_id, client_ip, False, reason)
        await session.commit()
        await _count_failure(redis, ads_id, client_ip, cfg["auth.lockout_minutes"])
        LOGINS.labels(mode=settings.auth_mode, result="failure").inc()
        raise invalid_credentials()
    if redis is not None:
        try:
            await cache_delete(redis, f"login:fail:user:{ads_id}")
        except (RedisError, OSError):
            pass  # the counter ends by itself
    if needs_rehash(hasher, user.password_hash):
        user.password_hash = await asyncio.to_thread(hash_password, hasher, password)
    now = utcnow()
    user.last_login_at = now
    tokens = _issue_tokens(
        session, settings, user.user_id, uuid.uuid4(), now + timedelta(hours=cfg["auth.session_hours"]),
        cfg["auth.access_token_minutes"],
    )  # fmt: skip
    await _record_attempt(session, settings, ads_id, client_ip, True, None)
    await session.commit()
    LOGINS.labels(mode=settings.auth_mode, result="success").inc()
    return tokens


async def refresh(session: AsyncSession, settings: Settings, refresh_value: str) -> Tokens:
    cfg = await _auth_settings(session)
    row = await queries.get_refresh_token(session, sha256_hex(refresh_value))
    if row is None:
        raise unauthenticated()
    now = utcnow()
    if row.revoked_at is not None:
        await queries.revoke_session(session, row.session_id, now)  # reuse: the whole session ends
        await session.commit()
        raise unauthenticated("Session revoked")
    if row.session_expires_at <= now:
        raise session_expired()
    user = await queries.get_user(session, row.user_id)
    if user is None or not user.is_active or user.is_deleted:
        raise unauthenticated("User is disabled")
    tokens = _issue_tokens(
        session,
        settings,
        row.user_id,
        row.session_id,
        row.session_expires_at,
        cfg["auth.access_token_minutes"],
    )
    await session.flush()
    new_row = (
        await session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(tokens.refresh_token))
        )
    ).scalar_one()
    row.revoked_at = now
    row.replaced_by = new_row.token_id
    await session.commit()
    return tokens


async def logout(session: AsyncSession, refresh_value: str | None) -> None:
    if not refresh_value:
        return
    row = await queries.get_refresh_token(session, sha256_hex(refresh_value))
    if row is not None:
        await queries.revoke_session(session, row.session_id, utcnow())
        await session.commit()


def _check_password_length(password: str, minimum: int) -> None:
    if len(password) < minimum:
        raise validation_error(f"Password must have at least {minimum} characters")


async def change_password(
    session: AsyncSession,
    redis: Redis | None,
    settings: Settings,
    hasher: PasswordHasher,
    principal: Principal,
    current: str,
    new: str,
) -> None:
    if settings.auth_mode != "local":
        raise forbidden("Passwords are managed by LDAP")
    user = await queries.get_user(session, principal.user_id, for_update=True)
    if user is None or not user.password_hash:
        raise unauthenticated()
    if not await asyncio.to_thread(verify_password, hasher, user.password_hash, current):
        raise invalid_credentials()
    _check_password_length(new, (await _auth_settings(session))["auth.min_password_length"])
    user.password_hash = await asyncio.to_thread(hash_password, hasher, new)
    user.updated_by = principal.user_id
    await queries.revoke_all_sessions(session, user.user_id, utcnow())
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="user.password.change",
        entity_type="user", entity_id=str(user.user_id),
    )  # fmt: skip
    await session.commit()
    await invalidate_users(redis, [user.user_id])


# ---------------------------------------------------------------- me


async def me(session: AsyncSession, principal: Principal) -> MeResponse:
    menus = await queries.menus_for_roles(session, list(principal.roles))
    scopes = [ScopeItem(scope_type="plant", sap_id=s) for s in sorted(principal.plant_scopes)] + [
        ScopeItem(scope_type="zone", zone_code=z) for z in sorted(principal.zone_scopes)
    ]
    return MeResponse(
        user_id=principal.user_id,
        ads_id=principal.ads_id,
        full_name=principal.full_name,
        email=principal.email,
        roles=list(principal.roles),
        permissions=sorted(principal.permissions),
        scopes=scopes,
        sees_all_plants=principal.sees_all_plants,
        menus=[
            MenuItem(
                menu_code=m.menu_code, parent_code=m.parent_code, label=m.label, route=m.route, icon=m.icon,
                sort_order=m.sort_order, enabled=m.is_active,
            )
            for m in menus
        ],
    )  # fmt: skip


# ---------------------------------------------------------------- users


def _mode(principal: Principal) -> Mode:
    if "user.manage_all" in principal.permissions:
        return "all"
    if "user.manage_plant" in principal.permissions:
        return "plant"
    raise forbidden()


async def _user_out(session: AsyncSession, user: User) -> UserOut:
    out = UserOut.model_validate(user)
    out.roles = await queries.roles_of(session, user.user_id)
    out.scopes = [
        ScopeItem(scope_type=s.scope_type, sap_id=s.sap_id, zone_code=s.zone_code)
        for s in await queries.scopes_of(session, user.user_id)
    ]
    return out


def _raise_if(problem: str | None) -> None:
    if problem:
        raise forbidden(problem)


async def _load_target(session: AsyncSession, principal: Principal, mode: Mode, user_id: int) -> User:
    user = await queries.get_user(session, user_id, for_update=True)
    if user is None or user.is_deleted:
        raise not_found("User not found")
    if mode == "plant":
        scopes = await queries.scopes_of(session, user_id)
        problem = rules.rule4_plant_incharge_may_manage(
            await queries.roles_of(session, user_id),
            [s.sap_id for s in scopes if s.sap_id],
            any(s.zone_code for s in scopes),
            set(principal.plant_scopes),
        )
        if problem:
            raise not_found("User not found")  # the same answer as for a user that does not exist
    return user


async def _validate_scopes(
    session: AsyncSession, principal: Principal, mode: Mode, roles: list[str], scopes: list[ScopeItem]
) -> list[ScopeRow]:
    items: list[ScopeRow] = []
    for s in scopes:
        if s.scope_type == "plant" and s.sap_id and not s.zone_code:
            items.append(("plant", s.sap_id, None))
        elif s.scope_type == "zone" and s.zone_code and not s.sap_id:
            items.append(("zone", None, s.zone_code))
        else:
            raise validation_error("A scope needs exactly one of sap_id (plant) or zone_code (zone)")
    if len(set(items)) != len(items):
        raise validation_error("A scope appears twice")
    plants = [sap for kind, sap, _ in items if kind == "plant" and sap]
    zones = [zone for kind, _, zone in items if kind == "zone" and zone]
    if mode == "plant" and (zones or not set(plants) <= set(principal.plant_scopes)):
        raise forbidden("A Plant Incharge may assign only the own plants")
    if await masters.existing_plants(session, plants) != set(plants):
        raise validation_error("Unknown plant in scopes")
    if await masters.existing_zones(session, zones) != set(zones):
        raise validation_error("Unknown zone in scopes")
    problem = rules.rule6_scope_matches_roles(roles, len(plants), len(zones))
    if problem:
        raise validation_error(problem)
    return items


def _check_roles_assignable(
    principal: Principal, mode: Mode, current: list[str], new: list[str], known: set[str]
) -> None:
    if not set(new) <= known:
        raise validation_error("Unknown role")
    _raise_if(
        rules.rule1_super_admin_only(
            principal.may_assign_super_admin, rules.touches_super_admin(current, new)
        )
    )
    if mode == "plant" and not set(new) <= rules.PLANT_INCHARGE_MAY_MANAGE:
        raise forbidden("A Plant Incharge may assign only Maintenance Officer, Planning Officer and Viewer")


async def list_users(
    session: AsyncSession, principal: Principal, page: int, page_size: int, search: str | None, sort: str
) -> UserPage:
    mode = _mode(principal)
    own = None if mode == "all" else sorted(principal.plant_scopes)
    if own is not None and not own:
        return UserPage(items=[], page=page, page_size=page_size, total=0)
    users, total = await queries.list_users(
        session, page=page, page_size=page_size, search=search, sort=sort, own_plants=own
    )
    return UserPage(
        items=[await _user_out(session, u) for u in users], page=page, page_size=page_size, total=total
    )


async def get_user_out(session: AsyncSession, principal: Principal, user_id: int) -> UserOut:
    mode = _mode(principal)
    return await _user_out(session, await _load_target(session, principal, mode, user_id))


async def _audit_state(session: AsyncSession, user: User) -> dict[str, Any]:
    scopes = await queries.scopes_of(session, user.user_id)
    return {
        "ads_id": user.ads_id, "full_name": user.full_name, "email": user.email, "is_active": user.is_active,
        "is_deleted": user.is_deleted, "roles": await queries.roles_of(session, user.user_id),
        "scopes": [{"sap_id": s.sap_id, "zone_code": s.zone_code} for s in scopes],
    }  # fmt: skip


async def create_user(
    session: AsyncSession,
    settings: Settings,
    hasher: PasswordHasher,
    principal: Principal,
    body: UserCreate,
) -> UserOut:
    mode = _mode(principal)
    ads_id = body.ads_id.strip().lower()
    if not ads_id or await queries.get_user_by_ads(session, ads_id) is not None:
        raise conflict("A user with this ADS ID already exists")
    roles = sorted(set(body.roles)) or (["viewer"] if mode == "plant" else [])
    _check_roles_assignable(principal, mode, [], roles, await queries.existing_role_codes(session))
    scopes_in = body.scopes
    if mode == "plant" and not scopes_in:
        if len(principal.plant_scopes) != 1:
            raise validation_error("Give the plant scope; you manage more than one plant")
        scopes_in = [ScopeItem(scope_type="plant", sap_id=next(iter(principal.plant_scopes)))]
    scopes = await _validate_scopes(session, principal, mode, roles, scopes_in)
    password_hash: str | None = None
    if settings.auth_mode == "local":
        if not body.password:
            raise validation_error("A password is needed in local mode")
        _check_password_length(body.password, (await _auth_settings(session))["auth.min_password_length"])
        password_hash = await asyncio.to_thread(hash_password, hasher, body.password)
    elif body.password:
        raise validation_error("Passwords are managed by LDAP")
    user = User(
        ads_id=ads_id, auth_source=settings.auth_mode, password_hash=password_hash, full_name=body.full_name,
        email=body.email, updated_by=principal.user_id,
    )  # fmt: skip
    session.add(user)
    await session.flush()
    await queries.replace_roles(session, user.user_id, roles, principal.user_id)
    await queries.replace_scopes(session, user.user_id, scopes, principal.user_id)
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="user.create",
        entity_type="user", entity_id=str(user.user_id), after=await _audit_state(session, user),
    )  # fmt: skip
    await session.commit()
    return await _user_out(session, user)


async def patch_user(
    session: AsyncSession, redis: Redis | None, principal: Principal, user_id: int, body: UserPatch
) -> UserOut:
    mode = _mode(principal)
    user = await _load_target(session, principal, mode, user_id)
    roles = await queries.roles_of(session, user_id)
    _raise_if(
        rules.rule1_super_admin_only(principal.may_assign_super_admin, rules.touches_super_admin(roles))
    )
    if body.is_active is False:
        _raise_if(
            rules.rule2_last_super_admin(
                rules.SUPER_ADMIN in roles and user.is_active,
                True,
                await queries.other_active_super_admins(session, user_id),
            )
        )
    before = await _audit_state(session, user)
    for field in body.model_fields_set:
        setattr(user, field, getattr(body, field))
    user.updated_by = principal.user_id
    user.updated_at = utcnow()
    if body.is_active is False:
        await queries.revoke_all_sessions(session, user_id, utcnow())
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="user.update",
        entity_type="user", entity_id=str(user_id), before=before, after=await _audit_state(session, user),
    )  # fmt: skip
    await session.commit()
    await invalidate_users(redis, [user_id])
    return await _user_out(session, user)


async def delete_user(session: AsyncSession, redis: Redis | None, principal: Principal, user_id: int) -> None:
    mode = _mode(principal)
    user = await _load_target(session, principal, mode, user_id)
    roles = await queries.roles_of(session, user_id)
    _raise_if(
        rules.rule1_super_admin_only(principal.may_assign_super_admin, rules.touches_super_admin(roles))
    )
    _raise_if(
        rules.rule2_last_super_admin(
            rules.SUPER_ADMIN in roles and user.is_active,
            True,
            await queries.other_active_super_admins(session, user_id),
        )
    )
    before = await _audit_state(session, user)
    user.is_deleted = True
    user.is_active = False
    user.updated_by = principal.user_id
    user.updated_at = utcnow()
    await queries.revoke_all_sessions(session, user_id, utcnow())
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="user.delete",
        entity_type="user", entity_id=str(user_id), before=before, after=await _audit_state(session, user),
    )  # fmt: skip
    await session.commit()
    await invalidate_users(redis, [user_id])


async def put_roles(
    session: AsyncSession, redis: Redis | None, principal: Principal, user_id: int, new_roles: list[str]
) -> UserOut:
    mode = _mode(principal)
    user = await _load_target(session, principal, mode, user_id)
    _raise_if(rules.rule3_not_self(principal.user_id, user_id))
    current = await queries.roles_of(session, user_id)
    roles = sorted(set(new_roles))
    _check_roles_assignable(principal, mode, current, roles, await queries.existing_role_codes(session))
    _raise_if(
        rules.rule2_last_super_admin(
            rules.SUPER_ADMIN in current and user.is_active,
            rules.SUPER_ADMIN not in roles,
            await queries.other_active_super_admins(session, user_id),
        )
    )
    scopes = await queries.scopes_of(session, user_id)
    problem = rules.rule6_scope_matches_roles(
        roles, sum(1 for s in scopes if s.sap_id), sum(1 for s in scopes if s.zone_code)
    )
    if problem:
        raise validation_error(problem)
    before = await _audit_state(session, user)
    await queries.replace_roles(session, user_id, roles, principal.user_id)
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="user.role.assign",
        entity_type="user", entity_id=str(user_id), before=before, after=await _audit_state(session, user),
    )  # fmt: skip
    await session.commit()
    await invalidate_users(redis, [user_id])
    return await _user_out(session, user)


async def put_scopes(
    session: AsyncSession,
    redis: Redis | None,
    principal: Principal,
    user_id: int,
    new_scopes: list[ScopeItem],
) -> UserOut:
    mode = _mode(principal)
    user = await _load_target(session, principal, mode, user_id)
    _raise_if(rules.rule3_not_self(principal.user_id, user_id))
    roles = await queries.roles_of(session, user_id)
    _raise_if(
        rules.rule1_super_admin_only(principal.may_assign_super_admin, rules.touches_super_admin(roles))
    )
    scopes = await _validate_scopes(session, principal, mode, roles, new_scopes)
    before = await _audit_state(session, user)
    await queries.replace_scopes(session, user_id, scopes, principal.user_id)
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="user.scope.assign",
        entity_type="user", entity_id=str(user_id), before=before, after=await _audit_state(session, user),
    )  # fmt: skip
    await session.commit()
    await invalidate_users(redis, [user_id])
    return await _user_out(session, user)


async def reset_password(
    session: AsyncSession,
    redis: Redis | None,
    settings: Settings,
    hasher: PasswordHasher,
    principal: Principal,
    user_id: int,
    new_password: str,
) -> None:
    if settings.auth_mode != "local":
        raise forbidden("Passwords are managed by LDAP")
    mode = _mode(principal)
    user = await _load_target(session, principal, mode, user_id)
    roles = await queries.roles_of(session, user_id)
    _raise_if(
        rules.rule1_super_admin_only(principal.may_assign_super_admin, rules.touches_super_admin(roles))
    )
    _check_password_length(new_password, (await _auth_settings(session))["auth.min_password_length"])
    user.password_hash = await asyncio.to_thread(hash_password, hasher, new_password)
    user.updated_by = principal.user_id
    await queries.revoke_all_sessions(session, user_id, utcnow())
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="user.password.reset",
        entity_type="user", entity_id=str(user_id),
    )  # fmt: skip
    await session.commit()
    await invalidate_users(redis, [user_id])


async def lookup_user(session: AsyncSession, principal: Principal, ads_id: str) -> LookupOut:
    """Exact ADS ID only (rule 5). A user the caller may not manage answers 404, like a missing one."""
    if "user.manage_plant" not in principal.permissions:
        raise forbidden()
    user = await queries.get_user_by_ads(session, ads_id.strip().lower())
    if user is None or user.is_deleted:
        raise not_found("User not found")
    scopes = await queries.scopes_of(session, user.user_id)
    if "user.manage_all" not in principal.permissions:
        problem = rules.rule4_plant_incharge_may_manage(
            await queries.roles_of(session, user.user_id),
            [s.sap_id for s in scopes if s.sap_id],
            any(s.zone_code for s in scopes),
            set(principal.plant_scopes),
        )
        if problem:
            raise not_found("User not found")
    return LookupOut(
        user_id=user.user_id, ads_id=user.ads_id, full_name=user.full_name, has_scope=bool(scopes)
    )


# ---------------------------------------------------------------- roles


async def list_roles(session: AsyncSession) -> list[RoleOut]:
    roles = list((await session.execute(select(Role).order_by(Role.role_code))).scalars())
    perms = (await session.execute(select(RolePermission))).scalars().all()
    menus = (await session.execute(select(RoleMenu))).scalars().all()
    return [
        RoleOut(
            role_code=r.role_code, role_name=r.role_name, scope_level=r.scope_level,
            permissions=sorted(p.permission_code for p in perms if p.role_code == r.role_code),
            menus=sorted(m.menu_code for m in menus if m.role_code == r.role_code),
        )
        for r in roles
    ]  # fmt: skip


async def _one_role(session: AsyncSession, role_code: str) -> RoleOut:
    return next(r for r in await list_roles(session) if r.role_code == role_code)


async def put_role_permissions(
    session: AsyncSession, redis: Redis | None, principal: Principal, role_code: str, permissions: list[str]
) -> RoleOut:
    if role_code not in await queries.existing_role_codes(session):
        raise not_found("Role not found")
    wanted = set(permissions)
    if not wanted <= set((await session.execute(select(Permission.permission_code))).scalars()):
        raise validation_error("Unknown permission")
    _raise_if(rules.rule1_super_admin_only(principal.may_assign_super_admin, role_code == rules.SUPER_ADMIN))
    _raise_if(rules.rule11_protected_permissions(role_code, wanted))
    before = (await _one_role(session, role_code)).permissions
    await session.execute(delete(RolePermission).where(RolePermission.role_code == role_code))
    for code in sorted(wanted):
        session.add(RolePermission(role_code=role_code, permission_code=code))
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="role.permissions.set",
        entity_type="role", entity_id=role_code,
        before={"permissions": before}, after={"permissions": sorted(wanted)},
    )  # fmt: skip
    await session.commit()
    await invalidate_users(redis, await queries.users_with_role(session, role_code))
    return await _one_role(session, role_code)


async def put_role_menus(
    session: AsyncSession, principal: Principal, role_code: str, menus: list[str]
) -> RoleOut:
    if role_code not in await queries.existing_role_codes(session):
        raise not_found("Role not found")
    if not set(menus) <= set((await session.execute(select(Menu.menu_code))).scalars()):
        raise validation_error("Unknown menu")
    _raise_if(rules.rule1_super_admin_only(principal.may_assign_super_admin, role_code == rules.SUPER_ADMIN))
    before = (await _one_role(session, role_code)).menus
    await session.execute(delete(RoleMenu).where(RoleMenu.role_code == role_code))
    for code in sorted(set(menus)):
        session.add(RoleMenu(role_code=role_code, menu_code=code))
    await write_audit(
        session, actor_user_id=principal.user_id, actor_label=principal.ads_id, action="role.menus.set",
        entity_type="role", entity_id=role_code,
        before={"menus": before}, after={"menus": sorted(set(menus))},
    )  # fmt: skip
    await session.commit()
    return await _one_role(session, role_code)


# ---------------------------------------------------------------- CLI support


async def create_user_direct(
    session: AsyncSession,
    hasher: PasswordHasher,
    *,
    ads_id: str,
    password: str,
    roles: list[str],
    scopes: list[ScopeRow],
    full_name: str | None,
) -> int:
    """Create a local user with no acting principal (CLI only). The audit actor label is `cli`."""
    user = User(
        ads_id=ads_id.strip().lower(), auth_source="local",
        password_hash=await asyncio.to_thread(hash_password, hasher, password), full_name=full_name,
    )  # fmt: skip
    session.add(user)
    await session.flush()
    await queries.replace_roles(session, user.user_id, roles, None)
    await queries.replace_scopes(session, user.user_id, scopes, None)
    await write_audit(
        session, actor_user_id=None, actor_label="cli", action="user.create", entity_type="user",
        entity_id=str(user.user_id), after=await _audit_state(session, user),
    )  # fmt: skip
    await session.commit()
    return user.user_id


async def user_exists(session: AsyncSession, ads_id: str) -> bool:
    return await queries.get_user_by_ads(session, ads_id.strip().lower()) is not None
