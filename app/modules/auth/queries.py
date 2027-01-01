"""Database reads and writes of the auth module."""

import uuid
from datetime import datetime

from sqlalchemy import and_, delete, exists, func, not_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import (
    LoginAttempt,
    Menu,
    RefreshToken,
    Role,
    RoleMenu,
    RolePermission,
    User,
    UserRole,
    UserScope,
)
from app.modules.auth.rules import PLANT_INCHARGE_MAY_MANAGE, SUPER_ADMIN


async def get_user(session: AsyncSession, user_id: int, *, for_update: bool = False) -> User | None:
    stmt = select(User).where(User.user_id == user_id)
    if for_update:
        stmt = stmt.with_for_update()
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_user_by_ads(session: AsyncSession, ads_id: str) -> User | None:
    return (await session.execute(select(User).where(User.ads_id == ads_id))).scalar_one_or_none()


async def roles_of(session: AsyncSession, user_id: int) -> list[str]:
    rows = await session.execute(select(UserRole.role_code).where(UserRole.user_id == user_id))
    return sorted(rows.scalars())


async def scopes_of(session: AsyncSession, user_id: int) -> list[UserScope]:
    rows = await session.execute(select(UserScope).where(UserScope.user_id == user_id))
    return list(rows.scalars())


async def permissions_of_roles(session: AsyncSession, roles: list[str]) -> set[str]:
    if not roles:
        return set()
    rows = await session.execute(
        select(RolePermission.permission_code).where(RolePermission.role_code.in_(roles))
    )
    return set(rows.scalars())


async def scope_levels_of_roles(session: AsyncSession, roles: list[str]) -> set[str]:
    if not roles:
        return set()
    rows = await session.execute(select(Role.scope_level).where(Role.role_code.in_(roles)))
    return set(rows.scalars())


async def existing_role_codes(session: AsyncSession) -> set[str]:
    return set((await session.execute(select(Role.role_code))).scalars())


async def menus_for_roles(session: AsyncSession, roles: list[str]) -> list[Menu]:
    if not roles:
        return []
    stmt = (
        select(Menu)
        .where(Menu.menu_code.in_(select(RoleMenu.menu_code).where(RoleMenu.role_code.in_(roles))))
        .order_by(Menu.sort_order)
    )
    return list((await session.execute(stmt)).scalars())


async def other_active_super_admins(session: AsyncSession, user_id: int) -> int:
    stmt = (
        select(func.count())
        .select_from(User)
        .join(UserRole, UserRole.user_id == User.user_id)
        .where(
            UserRole.role_code == SUPER_ADMIN, User.is_active, not_(User.is_deleted), User.user_id != user_id
        )
    )
    return int((await session.execute(stmt)).scalar_one())


async def users_with_role(session: AsyncSession, role_code: str) -> list[int]:
    return list(
        (await session.execute(select(UserRole.user_id).where(UserRole.role_code == role_code))).scalars()
    )


async def count_super_admins(session: AsyncSession) -> int:
    stmt = select(func.count()).select_from(UserRole).where(UserRole.role_code == SUPER_ADMIN)
    return int((await session.execute(stmt)).scalar_one())


def _own_plant_users(plants: list[str]):  # type: ignore[no-untyped-def]
    """Rules 4 and 8 in SQL: roles all officer or viewer, scopes all own plants."""
    foreign_scope = exists().where(
        UserScope.user_id == User.user_id,
        (UserScope.sap_id.is_(None)) | (UserScope.sap_id.notin_(plants)),
    )
    foreign_role = exists().where(
        UserRole.user_id == User.user_id, UserRole.role_code.notin_(sorted(PLANT_INCHARGE_MAY_MANAGE))
    )
    own_scope = exists().where(UserScope.user_id == User.user_id, UserScope.sap_id.in_(plants))
    return and_(own_scope, not_(foreign_scope), not_(foreign_role))


async def list_users(
    session: AsyncSession,
    *,
    page: int,
    page_size: int,
    search: str | None,
    sort: str,
    own_plants: list[str] | None,
) -> tuple[list[User], int]:
    """own_plants is None for user.manage_all; a plant list limits the answer to rule 4."""
    cond = [not_(User.is_deleted)]
    if search:
        like = f"%{search.lower()}%"
        cond.append((User.ads_id.like(like)) | (func.lower(func.coalesce(User.full_name, "")).like(like)))
    if own_plants is not None:
        cond.append(_own_plant_users(own_plants))
    columns = {"ads_id": User.ads_id, "full_name": User.full_name, "user_id": User.user_id}
    column = columns.get(sort.lstrip("-"), User.ads_id)
    order = column.desc() if sort.startswith("-") else column.asc()
    total = int((await session.execute(select(func.count()).select_from(User).where(*cond))).scalar_one())
    rows = await session.execute(
        select(User).where(*cond).order_by(order).limit(page_size).offset((page - 1) * page_size)
    )
    return list(rows.scalars()), total


async def replace_roles(
    session: AsyncSession, user_id: int, roles: list[str], assigned_by: int | None
) -> None:
    await session.execute(delete(UserRole).where(UserRole.user_id == user_id))
    for role in sorted(set(roles)):
        session.add(UserRole(user_id=user_id, role_code=role, assigned_by=assigned_by))
    await session.flush()


async def replace_scopes(
    session: AsyncSession,
    user_id: int,
    scopes: list[tuple[str, str | None, str | None]],
    assigned_by: int | None,
) -> None:
    await session.execute(delete(UserScope).where(UserScope.user_id == user_id))
    for scope_type, sap_id, zone_code in scopes:
        session.add(
            UserScope(
                user_id=user_id,
                scope_type=scope_type,
                sap_id=sap_id,
                zone_code=zone_code,
                assigned_by=assigned_by,
            )
        )
    await session.flush()


async def session_is_live(session: AsyncSession, user_id: int, session_id: uuid.UUID, now: datetime) -> bool:
    stmt = select(
        exists().where(
            RefreshToken.user_id == user_id,
            RefreshToken.session_id == session_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.session_expires_at > now,
        )
    )
    return bool((await session.execute(stmt)).scalar_one())


async def get_refresh_token(session: AsyncSession, token_hash: str) -> RefreshToken | None:
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    return (await session.execute(stmt)).scalar_one_or_none()


async def revoke_session(session: AsyncSession, session_id: uuid.UUID, now: datetime) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.session_id == session_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def revoke_all_sessions(session: AsyncSession, user_id: int, now: datetime) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def failures_since(
    session: AsyncSession, *, ads_id: str | None, client_ip: str | None, since: datetime
) -> int:
    """Failed attempts since the later of `since` and the last success; used when Redis is down."""
    column = LoginAttempt.ads_id == ads_id if ads_id is not None else LoginAttempt.client_ip == client_ip
    last_success = (
        await session.execute(
            select(func.max(LoginAttempt.attempted_at)).where(column, LoginAttempt.is_success)
        )
    ).scalar_one()
    start = max(since, last_success) if last_success else since
    stmt = (
        select(func.count())
        .select_from(LoginAttempt)
        .where(column, not_(LoginAttempt.is_success), LoginAttempt.attempted_at > start)
    )
    return int((await session.execute(stmt)).scalar_one())
