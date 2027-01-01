"""Admin settings endpoints (agent.md 14.5, 22)."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.deps import current_principal, get_session
from app.modules.auth.service import Principal
from app.modules.settings import service
from app.modules.settings.schemas import HistoryEntry, SettingOut, SettingsPatch

router = APIRouter(prefix="/admin/settings", tags=["admin: settings"])


@router.get("", response_model=list[SettingOut], summary="List settings (22.1)")
async def list_settings(
    principal: Principal = Depends(current_principal), session: AsyncSession = Depends(get_session)
) -> list[SettingOut]:
    """Needs settings.manage, or a role listed in editable_by_roles (then only those settings are listed)."""
    return [SettingOut.model_validate(r) for r in await service.list_settings(session, principal)]


@router.patch("", response_model=list[SettingOut], summary="Change settings, all or none (22.1)")
async def patch_settings(
    body: SettingsPatch,
    principal: Principal = Depends(current_principal),
    session: AsyncSession = Depends(get_session),
) -> list[SettingOut]:
    """Errors: 403 FORBIDDEN, 404 NOT_FOUND, 422 VALIDATION_ERROR."""
    return [
        SettingOut.model_validate(r) for r in await service.update_settings(session, principal, body.changes)
    ]


@router.get("/{key}/history", response_model=list[HistoryEntry], summary="Every value a setting has had")
async def setting_history(
    key: str, principal: Principal = Depends(current_principal), session: AsyncSession = Depends(get_session)
) -> list[HistoryEntry]:
    return [HistoryEntry.model_validate(r) for r in await service.history_of(session, principal, key)]
