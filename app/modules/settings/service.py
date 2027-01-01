"""Run-time settings (agent.md 22). Every change keeps history and an audit entry."""

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import forbidden, not_found, validation_error
from app.core.timeutils import utcnow
from app.modules.audit.service import write_audit
from app.modules.auth.service import Principal, existing_role_codes
from app.modules.settings.models import AppSetting, AppSettingHistory
from app.modules.settings.rules import validate_value
from app.modules.settings.schemas import SettingChange


async def get_setting(session: AsyncSession, key: str) -> Any | None:
    """Current value of a setting; None means not set."""
    row = await session.get(AppSetting, key)
    if row is None:
        raise KeyError(key)
    return row.value


async def get_int(session: AsyncSession, key: str) -> int:
    value = await get_setting(session, key)
    if not isinstance(value, int):
        raise ValueError(f"setting {key} is not set")
    return value


def _may_edit(principal: Principal, row: AppSetting) -> bool:
    return "settings.manage" in principal.permissions or bool(
        set(principal.roles) & set(row.editable_by_roles)
    )


async def list_settings(session: AsyncSession, principal: Principal) -> list[AppSetting]:
    rows = list((await session.execute(select(AppSetting).order_by(AppSetting.setting_key))).scalars())
    if "settings.manage" in principal.permissions:
        return rows
    mine = [r for r in rows if _may_edit(principal, r)]
    if not mine:
        raise forbidden()
    return mine


async def history_of(session: AsyncSession, principal: Principal, key: str) -> list[AppSettingHistory]:
    row = await session.get(AppSetting, key)
    if row is None:
        raise not_found("Setting not found")
    if not _may_edit(principal, row):
        raise forbidden()
    stmt = (
        select(AppSettingHistory)
        .where(AppSettingHistory.setting_key == key)
        .order_by(AppSettingHistory.valid_from.desc())
    )
    return list((await session.execute(stmt)).scalars())


async def update_settings(
    session: AsyncSession, principal: Principal, changes: list[SettingChange]
) -> list[AppSetting]:
    keys = [c.key for c in changes]
    if len(set(keys)) != len(keys):
        raise validation_error("A setting appears twice in the request")
    known_roles = await existing_role_codes(session)
    now = utcnow()
    updated: list[AppSetting] = []
    for change in changes:
        row = (
            await session.execute(
                select(AppSetting).where(AppSetting.setting_key == change.key).with_for_update()
            )
        ).scalar_one_or_none()
        if row is None:
            raise not_found(f"Setting {change.key} not found")
        if not _may_edit(principal, row):
            raise forbidden()
        before = {"value": row.value, "editable_by_roles": list(row.editable_by_roles)}
        if "value" in change.model_fields_set:
            _apply_value(row, change.value)
            if row.value != before["value"]:
                await session.execute(
                    update(AppSettingHistory)
                    .where(
                        AppSettingHistory.setting_key == row.setting_key, AppSettingHistory.valid_to.is_(None)
                    )
                    .values(valid_to=now)
                )
                session.add(
                    AppSettingHistory(
                        setting_key=row.setting_key,
                        value=row.value,
                        valid_from=now,
                        changed_by=principal.user_id,
                    )
                )
        if change.editable_by_roles is not None:
            if "settings.manage" not in principal.permissions:
                raise forbidden("Only settings.manage may change who edits a setting")
            if not change.editable_by_roles or not set(change.editable_by_roles) <= known_roles:
                raise validation_error("editable_by_roles must be a non-empty list of known roles")
            row.editable_by_roles = sorted(set(change.editable_by_roles))
        row.updated_at = now
        row.updated_by = principal.user_id
        await write_audit(
            session,
            actor_user_id=principal.user_id,
            actor_label=principal.ads_id,
            action="setting.update",
            entity_type="app_setting",
            entity_id=row.setting_key,
            before=before,
            after={"value": row.value, "editable_by_roles": list(row.editable_by_roles)},
        )
        updated.append(row)
    await session.commit()
    return updated


def _apply_value(row: AppSetting, value: Any | None) -> None:
    if value is None:
        if row.default_value is not None:
            raise validation_error(f"{row.setting_key} cannot be unset", {"key": row.setting_key})
        row.value = None
        return
    problem = validate_value(
        row.setting_key, row.value_type, value, row.min_value, row.max_value, row.allowed_values
    )
    if problem:
        raise validation_error(f"{row.setting_key}: {problem}", {"key": row.setting_key})
    row.value = value
