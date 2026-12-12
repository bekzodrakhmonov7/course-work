"""The most indexing work one hub may have waiting (SR-12): with `most_waiting_versions` versions of a hub waiting to
be indexed (a wiki-wide setting), an act that would write more for the hub is refused before anything of it is stored.

Waiting is queued or in a worker's hands, a version whose attempts did not succeed and that waits out its pause
included. A held version is not: it has passed the worker and waits for a hub administrator. Nor is a rebuild, which a
system administrator starts for every current version at once and which is never refused. Only the acts of editors are
refused: saving a page's text, restoring a version, creating a page and uploading an attachment of a searchable type.
Bringing a deleted page or an archived hub back, trying a failed version again and approving a held one are not.
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Attachment, AttachmentVersion, IndexingWork, Page, PageVersion, WorkState
from course_work.services.indexing_settings import indexing_tuning


class IndexingQueueFull(Exception):
    """The hub `hub_id` has `waiting` versions waiting to be indexed, and may have at most `most`; `by_id` is who was
    refused."""

    def __init__(self, hub_id: UUID, by_id: UUID, waiting: int, most: int):
        super().__init__(f"{waiting} versions of the hub are waiting to be indexed, the most it may have is {most}")
        self.hub_id, self.by_id, self.waiting, self.most = hub_id, by_id, waiting, most


async def waiting_in_hub(session: AsyncSession, hub_id: UUID) -> int:
    """How many rows of indexing work of the hub's page versions and attachment versions wait, rebuilds left out. One
    query, which finds the waiting rows by their state's index and their hub through the versions' keys."""
    return await session.scalar(
        select(func.count())
        .select_from(IndexingWork)
        .outerjoin(PageVersion, PageVersion.id == IndexingWork.page_version_id)
        .outerjoin(AttachmentVersion, AttachmentVersion.id == IndexingWork.attachment_version_id)
        .outerjoin(Attachment, Attachment.id == AttachmentVersion.attachment_id)
        .join(Page, Page.id == func.coalesce(PageVersion.page_id, Attachment.page_id))
        .where(
            IndexingWork.state.in_((WorkState.queued, WorkState.indexing)),
            IndexingWork.rebuild.is_(False),
            Page.hub_id == hub_id,
        )
    )


async def make_room(session: AsyncSession, hub_id: UUID, by_id: UUID) -> None:
    """Raise `IndexingQueueFull` if the hub already has as many versions waiting to be indexed as it may have. Call
    before anything of the act is stored. Two acts at once may each find room for one more."""
    most = (await indexing_tuning(session)).most_waiting_versions
    waiting = await waiting_in_hub(session, hub_id)
    if waiting >= most:
        raise IndexingQueueFull(hub_id, by_id, waiting, most)
