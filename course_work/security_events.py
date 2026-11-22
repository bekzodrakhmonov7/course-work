"""Security events: the one module that records them (FR-21, SR-14, GLOSSARY "Security event").

`record` adds the event to the caller's session, so it commits with the act it records and goes with it when the act
rolls back, and writes the event's line to the application log once it is committed. An event's details are a closed
set of short values per type, checked here: a count, a flag, an id or a value of an enumeration, never text a user
wrote. Nothing removes an event; the database refuses to change one (`APPEND_ONLY`).
"""

import enum
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import event as orm_event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from course_work.limits import Limit
from course_work.models import SECURITY_EVENTS_APPEND_ONLY as APPEND_ONLY
from course_work.models import Hub, SecurityEvent, User
from course_work.models import SecurityEventObject as ObjectType
from course_work.models import SecurityEventOutcome as Outcome
from course_work.models import SecurityEventType as EventType
from course_work.services.ai.providers import Provider

__all__ = ["APPEND_ONLY", "EventType", "ObjectType", "Outcome", "record", "source_address"]

logger = logging.getLogger(__name__)

# The details each type may hold, each with the one type its value must be of.
DETAILS: dict[EventType, dict[str, type]] = {
    EventType.provider_switched_off: {"hubs_given_the_default": int},
    EventType.provider_switched_on: {},
    # A question too long also gives its length, never its text.
    EventType.limit_refused: {"limit": Limit, "length": int},
}

# The line each type writes to the application log.
LINES: dict[EventType, Callable[[SecurityEvent, str | None], str]] = {
    EventType.provider_switched_off: lambda event, by: (
        f"Provider {event.object_id!r} switched off by {by!r} at {event.occurred_at.isoformat()}"
    ),
    EventType.provider_switched_on: lambda event, by: (
        f"Provider {event.object_id!r} switched on by {by!r} at {event.occurred_at.isoformat()}"
    ),
    EventType.limit_refused: lambda event, by: (
        f"Limit {event.details['limit']!r} refused a request{f' by {by!r}' if by else ''} from {event.source_address!r}"
        f" at {event.occurred_at.isoformat()}"
    ),
}

_PENDING = "security_events_pending"


def source_address(request: Request) -> str | None:
    """The client's address as the app sees it, the same the rate limiter keys on; proxy headers are not trusted."""
    return request.client.host if request.client else None


async def record(
    session: AsyncSession,
    event_type: EventType,
    *,
    actor: User | None = None,
    actor_email: str | None = None,
    object: Provider | tuple[ObjectType, UUID] | None = None,
    hub: Hub | UUID | None = None,
    outcome: Outcome = Outcome.success,
    source_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Add a security event to `session`; it is kept when the caller commits, and its log line written then.

    `actor_email` is the email address given by someone without an account; with `actor`, it is not kept. Raises
    TypeError or ValueError for details outside the type's closed set, or an object that is not a provider or an id.
    """
    object_type, object_id = _object(object)
    event = SecurityEvent(
        event_type=EventType(event_type),
        actor_id=actor.id if actor else None,
        actor_email=None if actor else actor_email,
        object_type=object_type,
        object_id=object_id,
        hub_id=hub.id if isinstance(hub, Hub) else hub,
        outcome=Outcome(outcome),
        source_address=source_address,
        details=_details(event_type, details or {}),
    )
    session.add(event)
    _pending(session).append((event, actor.email if actor else actor_email))


def _object(given) -> tuple[ObjectType | None, str | None]:
    if given is None:
        return None, None
    if isinstance(given, Provider):
        return ObjectType.provider, given.name
    kind, object_id = given
    if not isinstance(object_id, UUID):
        raise TypeError("an event's object is a provider or an id")
    return ObjectType(kind), str(object_id)


def _details(event_type: EventType, details: dict[str, Any]) -> dict[str, Any]:
    allowed = DETAILS[event_type]
    kept = {}
    for name, value in details.items():
        if name not in allowed:
            raise ValueError(f"{name!r} is not a detail of {event_type.value}")
        expected = allowed[name]
        if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
            raise TypeError(f"the detail {name!r} of {event_type.value} is a {expected.__name__}")
        kept[name] = value.value if isinstance(value, enum.Enum) else str(value) if isinstance(value, UUID) else value
    return kept


def _pending(session: AsyncSession) -> list[tuple[SecurityEvent, str | None]]:
    """The events added to `session` since its last commit or rollback; logged on commit, forgotten on rollback."""
    sync: Session = session.sync_session
    if _PENDING not in sync.info:
        sync.info[_PENDING] = []
        orm_event.listen(sync, "after_commit", _log_committed)
        orm_event.listen(sync, "after_rollback", _forget)
    return sync.info[_PENDING]


def _log_committed(sync: Session) -> None:
    pending, sync.info[_PENDING] = sync.info[_PENDING], []
    for event, by in pending:
        logger.warning(LINES[event.event_type](event, by))


def _forget(sync: Session) -> None:
    sync.info[_PENDING] = []
