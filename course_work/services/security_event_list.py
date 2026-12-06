"""The security events as system administrators read them (FR-21, SR-14): newest first, a page at a time, each naming
its actor and its hub."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Hub, SecurityEvent, SecurityEventOutcome, SecurityEventType, User
from course_work.paging import in_period, page_of
from course_work.schemas import SecurityEventActor, SecurityEventHub, SecurityEventPublic, SecurityEventsPage


async def events_page(
    session: AsyncSession,
    *,
    event_type: SecurityEventType | None = None,
    hub_id: UUID | None = None,
    actor_id: UUID | None = None,
    outcome: SecurityEventOutcome | None = None,
    from_: datetime | None = None,
    to: datetime | None = None,
    page: int = 1,
) -> SecurityEventsPage:
    """The events, newest first, filtered by type, hub, actor, outcome and period: from inclusive, to exclusive."""
    conditions = in_period(SecurityEvent.occurred_at, from_, to)
    for column, value in (
        (SecurityEvent.event_type, event_type),
        (SecurityEvent.hub_id, hub_id),
        (SecurityEvent.actor_id, actor_id),
        (SecurityEvent.outcome, outcome),
    ):
        if value is not None:
            conditions.append(column == value)
    rows, pages, total = await page_of(
        session,
        select(SecurityEvent, User, Hub)
        .outerjoin(User, User.id == SecurityEvent.actor_id)
        .outerjoin(Hub, Hub.id == SecurityEvent.hub_id)
        .where(*conditions)
        .order_by(SecurityEvent.occurred_at.desc(), SecurityEvent.id.desc()),
        page,
    )
    return SecurityEventsPage(
        events=[_public(event, actor, hub) for event, actor, hub in rows], page=page, pages=pages, total=total
    )


def _public(event: SecurityEvent, actor: User | None, hub: Hub | None) -> SecurityEventPublic:
    return SecurityEventPublic(
        occurred_at=event.occurred_at,
        type=event.event_type,
        actor=actor and SecurityEventActor(id=actor.id, name=actor.display_name, email=actor.email),
        actor_email=event.actor_email,
        by_operator=event.by_operator,
        object_type=event.object_type,
        object_id=event.object_id,
        hub=hub and SecurityEventHub(id=hub.id, name=hub.name),
        outcome=event.outcome,
        source_address=event.source_address,
        details=event.details,
    )
