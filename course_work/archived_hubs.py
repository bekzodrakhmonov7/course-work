"""Archived hubs: whether a hub is archived, and the two acts of a system administrator on it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Attachment, Hub, Page, User

if TYPE_CHECKING:  # the search index asks this module whether a hub is archived
    from course_work.services.search_index import SearchIndex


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


async def bring_hub_back(
    session: AsyncSession, hub: Hub, *, search_index: SearchIndex, defer: Callable[..., None]
) -> None:
    """Bring the archived hub back; who archived it and when is not kept. 409 for a hub that is not archived.

    Indexing that came to run while the hub was archived did nothing, so the
    indexing of every page and attachment of the hub is handed to `defer`
    (FastAPI's `background_tasks.add_task`) again and what was cut off catches up.
    """
    if not is_archived(hub):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This hub is not archived.")
    hub.archived_at = None
    hub.archived_by_id = None
    page_ids = list(await session.scalars(select(Page.id).where(Page.hub_id == hub.id)))
    attachment_ids = list(
        await session.scalars(
            select(Attachment.id).join(Page, Page.id == Attachment.page_id).where(Page.hub_id == hub.id)
        )
    )
    await session.commit()
    for page_id in page_ids:
        defer(search_index.sync_page, page_id)
    for attachment_id in attachment_ids:
        defer(search_index.sync_attachment, attachment_id)
