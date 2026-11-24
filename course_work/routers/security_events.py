"""The security events, for system administrators (FR-21, SR-14). Each page read is itself an event (SR-13)."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.deps import get_db, require_admin
from course_work.models import User
from course_work.schemas import SecurityEventsPage
from course_work.security_events import EventType, Outcome
from course_work.services.security_event_list import events_page

router = APIRouter(prefix="/admin/security-events", tags=["security events"])


@router.get("", response_model=SecurityEventsPage)
async def read_security_events(
    type_: EventType | None = Query(None, alias="type"),
    hub_id: UUID | None = None,
    actor_id: UUID | None = None,
    outcome: Outcome | None = None,
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    page: int = Query(1, ge=1),
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> SecurityEventsPage:
    """The security events, newest first, 50 a page, filtered by type, hub, actor, outcome and period: from
    inclusive, to exclusive. Each names its actor and its hub. The event of this reading is not on the page it reads."""
    found = await events_page(
        session,
        event_type=type_,
        hub_id=hub_id,
        actor_id=actor_id,
        outcome=outcome,
        from_=from_,
        to=to,
        page=page,
    )
    await security_events.record(
        session,
        EventType.security_events_viewed,
        actor=user,
        details={
            "type": type_,
            "hub_id": hub_id,
            "actor_id": actor_id,
            "outcome": outcome,
            "from": from_,
            "to": to,
            "page": page,
        },
    )
    await session.commit()
    return found
