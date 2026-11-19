"""Archived hubs: whether a hub is archived, what that refuses, and the two acts of a system administrator on it.

Routes ask here. The search index does not: it reads `Hub.archived_at` itself,
so that it stays free of request-level helpers (docs/adr/0002).
"""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import and_, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import HUB_WRITE_ROLES, get_hub_or_404, require_hub_role
from course_work.models import Hub, HubMembership, Page, User
from course_work.services.indexing import cancel_waiting_work, queue_the_newest


def is_archived(hub: Hub) -> bool:
    return hub.archived_at is not None


async def is_archived_now(session: AsyncSession, hub_id: UUID) -> bool:
    """Whether the hub is archived at this moment, read from the database rather than from a hub loaded earlier.

    For work that outlasts the request's first checks, such as an answer that is still arriving.
    """
    return bool(await session.scalar(select(exists().where(Hub.id == hub_id, Hub.archived_at.is_not(None)))))


def require_changeable(hub: Hub) -> None:
    """Refuse a change of the hub's pages or attachments when it is archived: an archived hub is read-only."""
    if is_archived(hub):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hub is read-only")


async def require_to_change(session: AsyncSession, hub_id: UUID, user: User) -> HubMembership:
    """Require a hub role that changes pages and attachments, in a hub that can be changed; returns the membership.

    The hub role is checked first.
    """
    hub = await get_hub_or_404(session, hub_id)
    membership = await require_hub_role(session, hub_id, user, HUB_WRITE_ROLES)
    require_changeable(hub)
    return membership


def require_takes_questions(hub: Hub) -> None:
    """403 for an archived hub: no chat session is started in it and no question asked."""
    if is_archived(hub):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hub is archived")


async def archive_hub(session: AsyncSession, hub: Hub, *, by: User, at: datetime) -> None:
    """Archive the hub, recording who did it and when, and cancel its waiting indexing work.

    409 for a hub that is already archived.
    """
    if is_archived(hub):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This hub is already archived.")
    hub.archived_at = at
    hub.archived_by_id = by.id
    await cancel_waiting_work(session, Page.hub_id == hub.id)
    await session.commit()


async def bring_hub_back(session: AsyncSession, hub: Hub, *, now: Callable[[], datetime]) -> None:
    """Bring the archived hub back; who archived it and when is not kept. 409 for a hub that is not archived.

    The indexing work archiving cancelled catches up: work for every newest version of a page of the hub that is
    not deleted, and of each of its attachments, that is not current is written with the change.
    """
    if not is_archived(hub):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This hub is not archived.")
    hub.archived_at = None
    hub.archived_by_id = None
    in_view = and_(Page.hub_id == hub.id, Page.deletion_id.is_(None))
    await queue_the_newest(session, pages=in_view, attachments=in_view, at=now())
    await session.commit()
