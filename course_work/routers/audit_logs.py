from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_current_user, get_db, get_hub_or_404, require_hub_role, require_superuser
from course_work.models import AuditLog, HubRole, User
from course_work.schemas import AuditLogPublic

router = APIRouter(tags=["audit logs"])


@router.get("/audit-logs", response_model=list[AuditLogPublic])
async def list_all_audit_logs(
    session: AsyncSession = Depends(get_db), _: User = Depends(require_superuser)
) -> list[AuditLog]:
    result = await session.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200))
    return list(result)


@router.get("/hubs/{hub_id}/audit-logs", response_model=list[AuditLogPublic])
async def list_hub_audit_logs(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AuditLog]:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    result = await session.scalars(
        select(AuditLog)
        .where(AuditLog.hub_id == hub_id)
        .order_by(AuditLog.created_at.desc())
        .limit(200)
    )
    return list(result)
