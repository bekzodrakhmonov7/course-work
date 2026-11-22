"""A hub's question records, for its hub administrators (FR-21). Each page read is a security event."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.deps import get_current_user, get_db, get_hub_access
from course_work.hub_access import HubAccess
from course_work.models import QuestionEnd, User
from course_work.schemas import QuestionRecordsPage
from course_work.security_events import EventType
from course_work.services.hub_question_records import RecordsPage, records_page

router = APIRouter(prefix="/hubs/{hub_id}/question-records", tags=["question records"])


@router.get("", response_model=QuestionRecordsPage)
async def read_question_records(
    hub_id: UUID,
    end: QuestionEnd | None = None,
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    page: int = Query(1, ge=1),
    hub_access: HubAccess = Depends(get_hub_access),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> RecordsPage:
    """The hub's records, newest first, 50 a page, filtered by end and by the UTC days from and to, both included;
    archived hub or not, with its embedding model or not."""
    access = await hub_access.read_question_records(hub_id)
    found = await records_page(session, access.hub.id, end=end, from_=from_, to=to, page=page)
    await security_events.record(
        session,
        EventType.question_records_viewed,
        actor=user,
        hub=access.hub,
        details={"end": end, "from": from_, "to": to, "page": page},
    )
    await session.commit()
    return found
