"""Requests refused outside the acts of a hub, each a security event (`access_refused`, SR-14).

A refusal is raised where it is found: `Refused` by the routes and their dependencies; the "not found" of pages,
attachments and hubs by their own modules. The application's handlers answer it as before and record its event here,
in a session of its own, for the request's transaction rolls back. The event names what the address names, the most
particular of its identifiers, and its hub when there is one; nothing of the body. A "not found" is recorded alike
whether the identifier exists nowhere or in a hub the asker's rules of the database hide (SR-04).
"""

from uuid import UUID

from fastapi import HTTPException, Request
from sqlalchemy import exists, select

from course_work import security_events
from course_work.models import Hub
from course_work.security_events import AccessRefusal, EventType, ObjectType, Outcome

__all__ = ["AccessRefusal", "Refused", "record", "remember_actor"]


class Refused(HTTPException):
    """A refusal that is a security event, answered as the HTTPException it is."""

    def __init__(self, refusal: AccessRefusal, status_code: int, detail: str):
        super().__init__(status_code=status_code, detail=detail)
        self.refusal = refusal


# The identifiers an address may hold, the most particular first, and the kind of object each names.
_IDENTIFIERS = (
    ("version_id", None),
    ("attachment_id", ObjectType.attachment),
    ("page_id", ObjectType.page),
    ("session_id", ObjectType.chat_session),
    ("invitation_id", ObjectType.invitation),
    ("user_id", ObjectType.user),
    ("name", ObjectType.provider),
    ("hub_id", ObjectType.hub),
)


def remember_actor(request: Request, user_id: UUID) -> None:
    """The user whose session the request carries: the actor of a refusal recorded while it is answered."""
    request.state.refusal_actor_id = user_id


async def record(request: Request, refusal: AccessRefusal) -> None:
    """Record the refusal of `request` as a security event, in a session of its own."""
    sessions = request.app.state.sessions
    hub_id = _uuid(request.path_params.get("hub_id"))
    if hub_id is not None:
        # A hub that does not exist is named as the object, never as the event's hub.
        async with sessions() as session:
            if not await session.scalar(select(exists().where(Hub.id == hub_id))):
                hub_id = None
    route = request.scope.get("route")
    await security_events.record_alone(
        sessions,
        EventType.access_refused,
        actor_id=getattr(request.state, "refusal_actor_id", None),
        target=_object(request),
        hub=hub_id,
        outcome=Outcome.refused,
        details={"act": getattr(route, "name", None), "refusal": refusal},
    )


def _object(request: Request) -> tuple[ObjectType, UUID | str] | None:
    """The most particular identifier the address gives, and its kind; a provider only by a name the installation
    has, any other only as an id."""
    params = request.path_params
    for name, kind in _IDENTIFIERS:
        given = params.get(name)
        if given is None:
            continue
        if kind is ObjectType.provider:
            if any(provider.name == given for provider in request.app.state.model_giver.providers):
                return kind, given
            return None
        if kind is None:
            kind = ObjectType.attachment_version if "attachment_id" in params else ObjectType.page_version
        identifier = _uuid(given)
        return (kind, identifier) if identifier else None
    return None


def _uuid(given: str | None) -> UUID | None:
    try:
        return UUID(given) if given else None
    except ValueError:
        return None
