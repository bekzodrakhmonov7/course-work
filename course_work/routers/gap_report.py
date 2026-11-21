"""A hub's gap report, for its editors and hub administrators."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_db, get_hub_access
from course_work.hub_access import HubAccess
from course_work.schemas import GapPublic
from course_work.services.gap_report import Gap, gap_report

router = APIRouter(prefix="/hubs/{hub_id}/gap-report", tags=["gap report"])


@router.get("", response_model=list[GapPublic])
async def read_gap_report(
    hub_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
    session: AsyncSession = Depends(get_db),
) -> list[Gap]:
    """The hub's gaps, already ordered; archived hub or not, with its embedding model or not. Read only."""
    await hub_access.read_gap_report(hub_id)
    return await gap_report(session, hub_id)
