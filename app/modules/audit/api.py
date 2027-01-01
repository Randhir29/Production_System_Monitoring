"""Audit log endpoint (agent.md 14.5, 7.12)."""

from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import date_range_too_large, validation_error
from app.core.timeutils import IST
from app.modules.audit import queries
from app.modules.audit.schemas import AuditEntry, AuditPage
from app.modules.auth.deps import get_session, require_permission
from app.modules.auth.service import Principal
from app.modules.settings.service import get_int

router = APIRouter(prefix="/admin/audit-log", tags=["admin: audit"])


@router.get("", response_model=AuditPage, summary="Audit log (7.12, 14.1)")
async def audit_log(
    from_date: date,
    to_date: date,
    entity_type: str | None = Query(None, max_length=60),
    entity_id: str | None = Query(None, max_length=80),
    actor_user_id: int | None = None,
    sap_id: str | None = Query(None, max_length=10),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    _: Principal = Depends(require_permission("audit.view")),
    session: AsyncSession = Depends(get_session),
) -> AuditPage:
    """The date range is mandatory. Errors: 422 DATE_RANGE_TOO_LARGE, 422 VALIDATION_ERROR."""
    if to_date < from_date:
        raise validation_error("to_date is before from_date")
    max_days = await get_int(session, "api.max_range_days")
    if (to_date - from_date).days + 1 > max_days:
        raise date_range_too_large(max_days)
    start = datetime.combine(from_date, time.min, tzinfo=IST)
    end = datetime.combine(to_date, time.min, tzinfo=IST) + timedelta(days=1) - timedelta(microseconds=1)
    rows, total = await queries.list_audit(
        session, from_ts=start, to_ts=end, entity_type=entity_type, entity_id=entity_id,
        actor_user_id=actor_user_id, sap_id=sap_id, page=page, page_size=page_size,
    )  # fmt: skip
    return AuditPage(
        items=[AuditEntry.model_validate(r) for r in rows], page=page, page_size=page_size, total=total
    )
