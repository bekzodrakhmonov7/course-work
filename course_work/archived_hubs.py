"""Archived hubs: whether a hub is archived, and the two acts of a system administrator on it.

What an archived hub refuses is asked of the module of hub access, which asks here (docs/adr/0015).
The search index does not: it reads `Hub.archived_at` itself,
so that it stays free of request-level helpers (docs/adr/0002).
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import and_
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.database import upkeep
from course_work import security_events
from course_work.models import Hub, Page, User
from course_work.security_events import EventType, ObjectType
from course_work.services.indexing import cancel_waiting_work, queue_the_newest


def is_archived(hub: Hub) -> bool:
    return hub.archived_at is not None


async def archive_hub(session: AsyncSession, hub: Hub, *, by: User, at: datetime) -> None:
    """Archive the hub, recording who did it and when, and cancel its waiting indexing work.

    409 for a hub that is already archived.
    """
    if is_archived(hub):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This hub is already archived.")
    hub.archived_at = at
    hub.archived_by_id = by.id
    async with upkeep(session):
        await cancel_waiting_work(session, Page.hub_id == hub.id)
    await security_events.record(session, EventType.hub_archived, actor=by, target=(ObjectType.hub, hub.id), hub=hub)
    await session.commit()


async def bring_hub_back(session: AsyncSession, hub: Hub, *, by: User, now: Callable[[], datetime]) -> None:
    """Bring the archived hub back; who archived it and when is not kept. 409 for a hub that is not archived.

    The indexing work archiving cancelled catches up: work for every newest version of a page of the hub that is
    not deleted, and of each of its attachments, that is not current is written with the change.
    """
    if not is_archived(hub):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This hub is not archived.")
    hub.archived_at = None
    hub.archived_by_id = None
    in_view = and_(Page.hub_id == hub.id, Page.deletion_id.is_(None))
    async with upkeep(session):
        await queue_the_newest(session, pages=in_view, attachments=in_view, at=now())
    await security_events.record(session, EventType.hub_brought_back, actor=by, target=(ObjectType.hub, hub.id), hub=hub)
    await session.commit()
