"""Append-only audit trail (agent.md 7.12). Secrets are never written."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import request_id_var
from app.modules.audit.models import AuditLog

SECRET_PARTS = ("password", "hash", "token", "secret")


def scrub(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    return {k: ("<hidden>" if any(p in k.lower() for p in SECRET_PARTS) else v) for k, v in data.items()}


async def write_audit(
    session: AsyncSession,
    *,
    actor_user_id: int | None,
    actor_label: str,
    action: str,
    entity_type: str,
    entity_id: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    sap_id: str | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_user_id=actor_user_id,
            actor_label=actor_label,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            sap_id=sap_id,
            before_data=scrub(before),
            after_data=scrub(after),
            request_id=request_id_var.get(),
        )
    )
    await session.flush()
