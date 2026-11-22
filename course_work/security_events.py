"""Security events: the one module that records them (FR-21, SR-14, GLOSSARY "Security event").

`record` adds the event to the caller's session, so it commits with the act it records and goes with it when the act
rolls back, and writes the event's line to the application log once it is committed. A refused or failed act whose
transaction rolls back keeps its event by `record_alone`, which commits it in a session of its own. An event's details
are a closed set of short values per type, checked here: a count, a flag, an id or a value of an enumeration or of the
configuration, never text a user wrote. Nothing removes an event; the database refuses to change one (`APPEND_ONLY`).

An event's network address is the request's, as the app sees it, unless the caller names one.
"""

import enum
import logging
from datetime import date
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import event as orm_event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session

from course_work.limits import Limit
from course_work.models import SECURITY_EVENTS_APPEND_ONLY as APPEND_ONLY
from course_work.models import Hub, QuestionEnd, SecurityEvent, User
from course_work.models import SecurityEventObject as ObjectType
from course_work.models import SecurityEventOutcome as Outcome
from course_work.models import SecurityEventType as EventType
from course_work.services.ai.providers import Provider

__all__ = [
    "APPEND_ONLY",
    "EventType",
    "ObjectType",
    "Outcome",
    "SignInFailure",
    "record",
    "record_alone",
    "remember_source_address",
    "source_address",
]

logger = logging.getLogger(__name__)


class SignInFailure(str, enum.Enum):
    """Why a sign-in failed, or a password or code asked inside a session was wrong."""

    no_account = "no_account"
    wrong_password = "wrong_password"
    deactivated = "deactivated"
    wrong_code = "wrong_code"
    locked_out = "locked_out"


_VERSION = {"version_number": int, "page_id": UUID, "attachment_id": UUID}

# The details each type may hold, each with the type its value must be of. `str` stands for a value of an
# enumeration of the code or a name from the configuration, never text a user wrote.
DETAILS: dict[EventType, dict[str, type]] = {
    EventType.provider_switched_off: {"hubs_given_the_default": int},
    EventType.provider_switched_on: {},
    EventType.sign_in_succeeded: {"recovery_code": bool, "remembered_browser": bool},
    EventType.sign_in_failed: {"reason": SignInFailure, "in_session": bool},
    EventType.lockout_started: {"failed_sign_ins": int},
    EventType.unlock_link_sent: {},
    EventType.unlock_link_used: {},
    EventType.authenticator_set_up: {},
    EventType.authenticator_moved: {},
    EventType.authenticator_turned_off: {},
    EventType.authenticator_reset: {"by_command": bool},
    EventType.recovery_code_used: {"left": int},
    EventType.recovery_codes_renewed: {},
    EventType.remembered_browsers_forgotten: {},
    EventType.two_step_sign_in_requirement_set: {"requirement": str},
    EventType.remembered_browsers_period_set: {"days": int, "switched_off": bool},
    EventType.invitation_sent: {"role": str},
    EventType.invitation_resent: {},
    EventType.invitation_revoked: {},
    EventType.invitation_accepted: {"role": str},
    EventType.password_reset_link_sent: {},
    EventType.password_reset: {},
    EventType.password_changed: {},
    EventType.account_changed: {"name_changed": bool, "active": bool},
    EventType.global_role_changed: {"before": str, "after": str},
    EventType.hub_created: {"policy": str, "embedding_model": str},
    EventType.hub_archived: {},
    EventType.hub_brought_back: {},
    EventType.hub_role_given: {"role": str, "before": str, "by_system_administrator": bool},
    EventType.member_removed: {"role": str},
    EventType.hub_model_changed: {"setting": str, "before": str, "after": str, "by_system": bool},
    EventType.hub_access_refused: {"act": str, "refusal": str},
    EventType.content_flagged: {**_VERSION, "saved_by": UUID},
    EventType.held_version_approved: _VERSION,
    EventType.held_version_rejected: _VERSION,
    EventType.restoring_period_set: {"days": int},
    EventType.question_records_period_set: {"days": int},
    # The filters of the page read, never more.
    EventType.question_records_viewed: {"end": QuestionEnd, "from": date, "to": date, "page": int},
    EventType.question_records_exported: {"format": str},
    # A question too long also gives its length, never its text.
    EventType.limit_refused: {"limit": Limit, "length": int},
}


def _line(event: SecurityEvent, by: str | None) -> str:
    """The line an event writes to the application log: all it holds."""
    what = f" {event.object_type.value} {event.object_id}" if event.object_type else ""
    hub = f" in hub {event.hub_id}" if event.hub_id else ""
    details = "".join(f", {name} {value}" for name, value in event.details.items())
    return (
        f"Security event {event.event_type.value} ({event.outcome.value}){what}{hub} by {by!r}"
        f" from {event.source_address} at {event.occurred_at.isoformat()}{details}"
    )


# The line a type writes in place of `_line`.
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
# The address of the request being answered, set by `remember_source_address`.
_SOURCE_ADDRESS: ContextVar[str | None] = ContextVar("security_event_source_address", default=None)


def source_address(request: Request) -> str | None:
    """The client's address as the app sees it, the same the rate limiter keys on; proxy headers are not trusted."""
    return request.client.host if request.client else None


async def remember_source_address(request: Request, call_next):
    """Middleware: the events recorded while `request` is answered, its follow-up work included, carry its address."""
    token = _SOURCE_ADDRESS.set(source_address(request))
    try:
        return await call_next(request)
    finally:
        _SOURCE_ADDRESS.reset(token)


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

    `actor_email` is the email address given by someone without an account; with `actor`, it is not kept. A detail
    given as None is left out. Raises TypeError or ValueError for details outside the type's closed set, or an object
    that is not a provider or an id.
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
        source_address=source_address or _SOURCE_ADDRESS.get(),
        details=_details(event_type, details or {}),
    )
    session.add(event)
    _pending(session).append((event, actor.email if actor else actor_email))


async def record_alone(sessions: async_sessionmaker, event_type: EventType, *, actor_id: UUID | None = None, **given) -> None:
    """Record a security event in a session of its own and commit it: the event of an act that is refused or fails,
    whose own transaction rolls back. `actor_id` names the actor; the rest is as `record` takes it."""
    async with sessions() as session:
        actor = await session.get(User, actor_id) if actor_id else None
        await record(session, event_type, actor=actor, **given)
        await session.commit()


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
        if value is None:
            continue
        expected = allowed[name]
        if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
            raise TypeError(f"the detail {name!r} of {event_type.value} is a {expected.__name__}")
        if isinstance(value, enum.Enum):
            value = value.value
        elif isinstance(value, UUID):
            value = str(value)
        elif isinstance(value, date):
            value = value.isoformat()
        kept[name] = value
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
        logger.warning(LINES.get(event.event_type, _line)(event, by))


def _forget(sync: Session) -> None:
    sync.info[_PENDING] = []
