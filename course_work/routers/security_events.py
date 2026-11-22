"""The security events, for system administrators (FR-21, SR-14). Reading them is not itself an event."""

from datetime import datetime
from math import ceil
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_db, require_admin
from course_work.models import Hub, SecurityEvent, User
from course_work.schemas import SecurityEventActor, SecurityEventHub, SecurityEventPublic, SecurityEventsPage
from course_work.security_events import EventType, Outcome

router = APIRouter(prefix="/admin/security-events", tags=["security events"])

PER_PAGE = 50


@router.get("", response_model=SecurityEventsPage)
async def read_security_events(
    type: EventType | None = None,
    hub_id: UUID | None = None,
    actor_id: UUID | None = None,
    outcome: Outcome | None = None,
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    page: int = Query(1, ge=1),
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> SecurityEventsPage:
    """The security events, newest first, 50 a page, filtered by type, hub, actor, outcome and period: from
    inclusive, to exclusive. Each names its actor and its hub."""
    conditions = []
    if type is not None:
        conditions.append(SecurityEvent.event_type == type)
    if hub_id is not None:
        conditions.append(SecurityEvent.hub_id == hub_id)
    if actor_id is not None:
        conditions.append(SecurityEvent.actor_id == actor_id)
    if outcome is not None:
        conditions.append(SecurityEvent.outcome == outcome)
    if from_ is not None:
        conditions.append(SecurityEvent.occurred_at >= from_)
    if to is not None:
        conditions.append(SecurityEvent.occurred_at < to)

    total = await session.scalar(select(func.count()).select_from(SecurityEvent).where(*conditions))
    rows = await session.execute(
        select(SecurityEvent, User, Hub)
        .outerjoin(User, User.id == SecurityEvent.actor_id)
        .outerjoin(Hub, Hub.id == SecurityEvent.hub_id)
        .where(*conditions)
        .order_by(SecurityEvent.occurred_at.desc(), SecurityEvent.id.desc())
        .offset((page - 1) * PER_PAGE)
        .limit(PER_PAGE)
    )
    return SecurityEventsPage(
        events=[_public(event, actor, hub) for event, actor, hub in rows],
        page=page,
        pages=ceil(total / PER_PAGE),
        total=total,
    )


def _public(event: SecurityEvent, actor: User | None, hub: Hub | None) -> SecurityEventPublic:
    return SecurityEventPublic(
        occurred_at=event.occurred_at,
        type=event.event_type,
        actor=actor and SecurityEventActor(id=actor.id, name=actor.full_name or actor.email, email=actor.email),
        actor_email=event.actor_email,
        object_type=event.object_type,
        object_id=event.object_id,
        hub=hub and SecurityEventHub(id=hub.id, name=hub.name),
        outcome=event.outcome,
        source_address=event.source_address,
        details=event.details,
    )
