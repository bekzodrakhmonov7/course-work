"""Security events: the one module that records them (FR-21, SR-14, GLOSSARY "Security event").

`record` adds the event to the caller's session, so it commits with the act it records and goes with it when the act
rolls back, and writes the event's line to the application log once it is committed. A refused or failed act whose
transaction rolls back keeps its event by `record_alone`, which commits it in a session of its own. An event's details
are a closed set of short values per type, checked here: a count, a flag, a moment, an id or a value of an enumeration
of the code, or a name from the configuration or from the malware scanner's signatures, never text a user wrote.
Nothing removes an event; the database refuses to change one (`APPEND_ONLY`). With each event goes a row that says
it is not yet sent to the log destination, which the worker removes once it is
(`course_work.services.log_destination`).

An event's network address is the request's, as the app sees it, unless the caller names one.
"""

import enum
import logging
from collections.abc import Callable
from contextvars import ContextVar
from datetime import date, datetime
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import event as orm_event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session

from course_work.hub_acts import HubAct
from course_work.limits import Limit
from course_work.models import SECURITY_EVENTS_APPEND_ONLY as APPEND_ONLY
from course_work.models import (
    GlobalRole,
    Hub,
    HubRole,
    MailTls,
    ModelPolicy,
    QuestionEnd,
    SecurityEvent,
    UnsentSecurityEvent,
    User,
)
from course_work.models import SecurityEventObject as ObjectType
from course_work.models import SecurityEventOutcome as Outcome
from course_work.models import SecurityEventType as EventType
from course_work.services.ai.providers import Provider
from course_work.services.hub_question_records import ExportFormat

__all__ = [
    "APPEND_ONLY",
    "AccessRefusal",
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


class AccessRefusal(str, enum.Enum):
    """Why a request was refused outside the acts of a hub (`EventType.access_refused`)."""

    not_signed_in = "not_signed_in"
    not_administrator = "not_administrator"
    not_the_person = "not_the_person"
    # Nothing of the kind at the address, as the asker's rules of the database see it; whether another hub holds it
    # is not looked for (SR-04).
    not_found = "not_found"


class Flag:
    """The type of a detail that is a flag: given as a bool, kept only when true."""


class Name:
    """The type of a detail that is a name from the configuration or the code: a provider's model, a setting, the
    class of a refusal, a signature of the malware scanner's. Given as a str."""


_CHANGED = ("_before", "_after")


def changed(**types: type) -> dict[str, type]:
    """The details of a change of wiki-wide settings (`course_work.services.wiki_wide_settings`): the old and new value
    of each one changed, `<name>_before` and `<name>_after`, each of its type or None, kept as such: a value not set,
    or switched off; a secret's as "set" or "not set", a `Name`."""
    return {f"{name}{when}": kind for name, kind in types.items() for when in _CHANGED}


_VERSION = {"version_number": int, "page_id": UUID, "attachment_id": UUID}

# The details each type may hold, each with the type its value must be of.
DETAILS: dict[EventType, dict[str, type]] = {
    EventType.provider_switched_off: {"hubs_given_the_default": int},
    EventType.provider_switched_on: {},
    EventType.provider_registered: {},
    # The old and new address, never the access key.
    EventType.provider_changed: {**changed(address=Name), "access_key_changed": Flag},
    EventType.provider_removed: {},
    EventType.model_added: {"model": Name, "purpose": Name},
    EventType.model_removed: {"model": Name, "purpose": Name},
    # The purpose is answering or embedding; each model by its provider and name.
    # For embedding, how many hubs that followed the default were pinned to the former one, each recorded as a change of
    # its embedding model.
    EventType.default_model_set: {"purpose": Name, **changed(model=Name), "hubs_pinned": int},
    # The limit is relevance or checking.
    EventType.model_limit_set: {"limit": Name, **changed(limit=float)},
    EventType.provider_error: {"model": Name, "timed_out": Flag},
    EventType.sign_in_succeeded: {"recovery_code": Flag, "remembered_browser": Flag},
    EventType.sign_in_failed: {"reason": SignInFailure, "in_session": Flag},
    EventType.lockout_started: {"failed_sign_ins": int, "locked_until": datetime},
    EventType.unlock_link_sent: {},
    EventType.unlock_link_used: {},
    EventType.authenticator_set_up: {},
    EventType.authenticator_moved: {},
    EventType.authenticator_turned_off: {},
    EventType.authenticator_reset: {"by_command": Flag},
    EventType.recovery_code_used: {"left": int},
    EventType.recovery_codes_renewed: {},
    EventType.remembered_browsers_forgotten: {},
    EventType.two_step_sign_in_requirement_set: changed(required=bool),
    # None after: remembering switched off.
    EventType.remembered_browsers_period_set: changed(remembered_browser_days=int),
    EventType.invitation_sent: {"role": GlobalRole},
    EventType.invitation_resent: {},
    EventType.invitation_revoked: {},
    EventType.invitation_accepted: {"role": GlobalRole},
    EventType.password_reset_link_sent: {},
    EventType.password_reset: {},
    EventType.password_changed: {},
    EventType.account_changed: {"name_changed": Flag, "active": bool},
    EventType.account_pseudonymised: {},
    EventType.personal_data_exported: {},
    EventType.global_role_changed: {"before": GlobalRole, "after": GlobalRole},
    EventType.hub_created: {"policy": ModelPolicy, "embedding_model": Name},
    EventType.hub_archived: {},
    EventType.hub_brought_back: {},
    EventType.hub_role_given: {"role": HubRole, "before": HubRole, "by_system_administrator": Flag},
    EventType.member_removed: {"role": HubRole},
    EventType.hub_model_changed: {"setting": Name, "before": Name, "after": Name, "by_system": Flag},
    EventType.hub_access_refused: {"act": HubAct, "refusal": Name},
    # The act is the name of the route asked.
    EventType.access_refused: {"act": Name, "refusal": AccessRefusal},
    EventType.content_flagged: {**_VERSION, "saved_by": UUID},
    EventType.held_version_approved: _VERSION,
    EventType.held_version_rejected: _VERSION,
    EventType.restoring_period_set: changed(days=int),
    EventType.question_records_period_set: changed(days=int),
    EventType.link_lifetimes_set: changed(invitation_hours=int, reset_link_hours=int),
    EventType.session_times_set: changed(idle_minutes=int, lifetime_hours=int),
    EventType.attachment_limits_set: changed(largest_attachment_mb=int, largest_unpacked_attachment_mb=int),
    EventType.indexing_settings_set: changed(
        delay_notice_minutes=int, most_waiting_versions=int, passage_size_tokens=int, passage_overlap_tokens=int
    ),
    EventType.assistant_set: changed(
        chat_exchanges_sent=int,
        sentences_given=int,
        neighbours_each_side=int,
        prompt_max_tokens=int,
        question_max_chars=int,
        answer_first_token_wait_seconds=int,
        answer_between_tokens_wait_seconds=int,
    ),
    EventType.usage_limits_set: changed(questions_per_minute=int, user_daily_tokens=int, hub_daily_tokens=int),
    EventType.lockout_set: changed(
        failed_sign_ins=int, window_minutes=int, lockout_minutes=int, unlock_links_per_lockout=int
    ),
    EventType.password_rule_set: changed(shortest=int, longest=int),
    EventType.request_limit_set: changed(per_minute=int),
    EventType.link_interval_set: changed(minutes=int),
    EventType.mail_settings_set: changed(
        host=Name, port=int, tls=MailTls, username=Name, password=Name, timeout_seconds=int, sender=Name
    ),
    # The mail server's error, when it did not take the test mail.
    EventType.test_mail_sent: {"error": Name},
    # The filters of the page read, never more.
    EventType.question_records_viewed: {"end": QuestionEnd, "from": date, "to": date, "page": int},
    EventType.question_records_exported: {"format": ExportFormat},
    EventType.gap_report_viewed: {},
    # The filters of the page read, never more.
    EventType.security_events_viewed: {
        "type": EventType,
        "hub_id": UUID,
        "actor_id": UUID,
        "outcome": Outcome,
        "from": datetime,
        "to": datetime,
        "page": int,
    },
    EventType.usage_viewed: {"from": datetime, "to": datetime},
    # The version by its ids and number, never the file's name.
    EventType.attachment_downloaded: _VERSION,
    # The scanner's name for what it reported, and what the bytes are: the version handed over or indexed by its ids
    # and number, an upload by its page alone, for it was not stored.
    EventType.malware_flagged: {**_VERSION, "signature": Name},
    EventType.malware_scan_failed: _VERSION,
    # A question too long also gives its length, never its text.
    EventType.limit_refused: {"limit": Limit, "length": int},
    # The operator's: the number of the key, and of the items re-encrypted to it.
    EventType.data_key_added: {"key_number": int},
    EventType.stored_data_re_encrypted: {
        "key_number": int,
        "attachment_files": int,
        "authenticator_secrets": int,
        "access_keys": int,
        "setting_secrets": int,
    },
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
_NUMBER_AND_TIME = text("SELECT nextval(pg_get_serial_sequence('security_events', 'id')), now()")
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
    by_operator: bool = False,
    target: Provider | tuple[ObjectType, UUID | str] | None = None,
    hub: Hub | UUID | None = None,
    outcome: Outcome = Outcome.success,
    source_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Add a security event to `session`; it is kept when the caller commits, and its log line written then.

    `target` is what the event is about: a provider, or a kind of object and its id (a provider's name for a provider).
    `actor_email` is the email address given by someone without an account; with `actor`, it is not kept. An event
    `by_operator` is the operator's, done on the server: it takes neither `actor` nor `actor_email`. A detail
    given as None is left out, unless it is an old or new value of a setting. Raises TypeError or ValueError for details outside the type's closed set, or a target
    that is not a provider or an id.
    """
    if by_operator and (actor or actor_email):
        raise ValueError("an event of the operator's names no user")
    object_type, object_id = _target(target)
    # Its number and the database's clock are asked first, not read back from the insert: an INSERT ... RETURNING
    # would need the right to read every event, which only a system administrator's account has (docs/adr/0021).
    number, occurred_at = (await session.execute(_NUMBER_AND_TIME)).one()
    event = SecurityEvent(
        id=number,
        occurred_at=occurred_at,
        event_type=EventType(event_type),
        actor_id=actor.id if actor else None,
        actor_email=None if actor else actor_email,
        by_operator=by_operator,
        object_type=object_type,
        object_id=object_id,
        hub_id=hub.id if isinstance(hub, Hub) else hub,
        outcome=Outcome(outcome),
        source_address=source_address or _SOURCE_ADDRESS.get(),
        details=_details(event_type, details or {}),
    )
    session.add(event)
    # Kept with the event until the worker has sent it to the log destination (docs/adr/0032).
    session.add(UnsentSecurityEvent(event_id=number))
    _pending(session).append((event, "operator" if by_operator else actor.email if actor else actor_email))


async def record_alone(sessions: async_sessionmaker, event_type: EventType, *, actor_id: UUID | None = None, **given) -> None:
    """Record a security event in a session of its own and commit it: the event of an act that is refused or fails,
    whose own transaction rolls back. `actor_id` names the actor; the rest is as `record` takes it."""
    async with sessions() as session:
        actor = await session.get(User, actor_id) if actor_id else None
        await record(session, event_type, actor=actor, **given)
        await session.commit()


def _target(given) -> tuple[ObjectType | None, str | None]:
    if given is None:
        return None, None
    if isinstance(given, Provider):
        return ObjectType.provider, given.name
    kind, object_id = given
    kind = ObjectType(kind)
    if not (isinstance(object_id, UUID) or (kind is ObjectType.provider and isinstance(object_id, str))):
        raise TypeError("an event's target is a provider or an id")
    return kind, str(object_id)


def _details(event_type: EventType, details: dict[str, Any]) -> dict[str, Any]:
    allowed = DETAILS[event_type]
    kept = {}
    for name, value in details.items():
        if name not in allowed:
            raise ValueError(f"{name!r} is not a detail of {event_type.value}")
        if value is None:
            # An old or new value of a setting that is None is a value; any other detail given as None is left out.
            if name.endswith(_CHANGED):
                kept[name] = None
            continue
        expected = allowed[name]
        if expected is Flag:
            if not isinstance(value, bool):
                raise TypeError(f"the detail {name!r} of {event_type.value} is a flag")
            if value:
                kept[name] = True
            continue
        if expected is Name:
            expected = str
        if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
            raise TypeError(f"the detail {name!r} of {event_type.value} is a {expected.__name__}")
        if issubclass(expected, enum.Enum):
            value = expected(value).value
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
