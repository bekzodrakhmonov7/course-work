"""Archived hubs: whether a hub is archived, and the two acts of a system administrator on it."""

from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Hub, User


def is_archived(hub: Hub) -> bool:
    return hub.archived_at is not None


def require_changeable(hub: Hub) -> None:
    """Refuse a change of the hub's pages or attachments when it is archived: an archived hub is read-only."""
    if is_archived(hub):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hub is read-only")


async def archive_hub(session: AsyncSession, hub: Hub, *, by: User, at: datetime) -> None:
    """Archive the hub, recording who did it and when. 409 for a hub that is already archived."""
    if is_archived(hub):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This hub is already archived.")
    hub.archived_at = at
    hub.archived_by_id = by.id
    await session.commit()


async def bring_hub_back(session: AsyncSession, hub: Hub) -> None:
    """Bring the archived hub back; who archived it and when is not kept. 409 for a hub that is not archived."""
    if not is_archived(hub):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This hub is not archived.")
    hub.archived_at = None
    hub.archived_by_id = None
    await session.commit()
