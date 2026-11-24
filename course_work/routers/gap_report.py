"""A hub's gap report, for its editors and hub administrators. Each opening is a security event (SR-13, SR-15)."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.deps import get_current_user, get_db, get_hub_access
from course_work.hub_access import HubAccess
from course_work.models import User
from course_work.schemas import GapPublic
from course_work.security_events import EventType
from course_work.services.gap_report import Gap, gap_report

router = APIRouter(prefix="/hubs/{hub_id}/gap-report", tags=["gap report"])


@router.get("", response_model=list[GapPublic])
async def read_gap_report(
    hub_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[Gap]:
    """The hub's gaps, already ordered; archived hub or not, with its embedding model or not. Read only."""
    access = await hub_access.read_gap_report(hub_id)
    gaps = await gap_report(session, hub_id)
    await security_events.record(session, EventType.gap_report_viewed, actor=user, hub=access.hub)
    await session.commit()
    return gaps
