from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog


async def list_audit(
    session: AsyncSession,
    *,
    from_ts: datetime,
    to_ts: datetime,
    entity_type: str | None,
    entity_id: str | None,
    actor_user_id: int | None,
    sap_id: str | None,
    page: int,
    page_size: int,
) -> tuple[list[AuditLog], int]:
    cond = [AuditLog.occurred_at >= from_ts, AuditLog.occurred_at <= to_ts]
    if entity_type:
        cond.append(AuditLog.entity_type == entity_type)
    if entity_id:
        cond.append(AuditLog.entity_id == entity_id)
    if actor_user_id is not None:
        cond.append(AuditLog.actor_user_id == actor_user_id)
    if sap_id:
        cond.append(AuditLog.sap_id == sap_id)
    total = int((await session.execute(select(func.count()).select_from(AuditLog).where(*cond))).scalar_one())
    stmt = select(AuditLog).where(*cond).order_by(AuditLog.occurred_at.desc(), AuditLog.audit_id.desc())
    rows = await session.execute(stmt.limit(page_size).offset((page - 1) * page_size))
    return list(rows.scalars()), total
