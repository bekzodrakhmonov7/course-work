"""The "needs attention" list of a hub: its failed versions, for its hub administrators (FR-08).

A version is on the list while its index status is failed and it is the newest of its page or attachment, on a page
that is not deleted. A hub administrator may take it off; its status stays failed, and it is on the list again only
once its work fails again, after it was tried again.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Attachment, AttachmentVersion, IndexingState, IndexingWork, Page, PageVersion, User
from course_work.services.indexing import index_statuses_of_attachments, index_statuses_of_pages


@dataclass(frozen=True)
class Entry:
    """A failed version on the list.

    version_id       of the page version or the attachment version
    attachment_id    and attachment_name: None for a page version
    saved_by         None when that user is gone
    """

    page_id: UUID
    page_title: str
    attachment_id: UUID | None
    attachment_name: str | None
    version_id: UUID
    version_number: int
    saved_by: User | None
    saved_at: datetime
    reason: str


class NotOnTheList(Exception):
    """The version is not on the hub's list."""


async def needs_attention(session: AsyncSession, hub_id: UUID) -> list[Entry]:
    """The hub's list, newest saved first."""
    in_hub = and_(Page.hub_id == hub_id, Page.deletion_id.is_(None))
    # A version is among those that may be on the list while a failure of its work as a new version has not been
    # taken off; a rebuild that fails leaves its version current and done.
    failures = select(IndexingWork).where(
        IndexingWork.state == IndexingState.failed,
        IndexingWork.rebuild.is_(False),
        IndexingWork.taken_off_the_list.is_(False),
    )
    page_versions = (
        await session.execute(
            select(PageVersion, Page.title, User)
            .join(Page, Page.id == PageVersion.page_id)
            .outerjoin(User, User.id == PageVersion.created_by_id)
            .where(in_hub, PageVersion.id.in_(failures.with_only_columns(IndexingWork.page_version_id)))
        )
    ).all()
    attachment_versions = (
        await session.execute(
            select(AttachmentVersion, Attachment, Page.title, User)
            .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
            .join(Page, Page.id == Attachment.page_id)
            .outerjoin(User, User.id == AttachmentVersion.created_by_id)
            .where(in_hub, AttachmentVersion.id.in_(failures.with_only_columns(IndexingWork.attachment_version_id)))
        )
    ).all()
    of_pages = await index_statuses_of_pages(session, list({v.page_id for v, _, _ in page_versions}))
    of_attachments = await index_statuses_of_attachments(
        session, list({v.attachment_id for v, _, _, _ in attachment_versions})
    )

    entries = []
    for version, title, user in page_versions:
        statuses = of_pages[version.page_id]
        status = statuses[version.version_number]
        if status.state == IndexingState.failed and version.version_number == max(statuses):
            entries.append(
                Entry(version.page_id, title, None, None, version.id, version.version_number, user, status.saved_at,
                      status.reason)
            )
    for version, attachment, title, user in attachment_versions:
        statuses = of_attachments[attachment.id]
        status = statuses[version.version_number]
        if status.state == IndexingState.failed and version.version_number == max(statuses):
            entries.append(
                Entry(attachment.page_id, title, attachment.id, attachment.filename, version.id,
                      version.version_number, user, status.saved_at, status.reason)
            )
    return sorted(entries, key=lambda entry: entry.saved_at, reverse=True)


async def take_off_the_list(session: AsyncSession, hub_id: UUID, version_id: UUID) -> None:
    """Take the version off the hub's list, and commit; its index status stays failed. `NotOnTheList` unless it is
    on the list."""
    if not any(entry.version_id == version_id for entry in await needs_attention(session, hub_id)):
        raise NotOnTheList()
    await session.execute(
        update(IndexingWork)
        .where(
            IndexingWork.state == IndexingState.failed,
            or_(IndexingWork.page_version_id == version_id, IndexingWork.attachment_version_id == version_id),
        )
        .values(taken_off_the_list=True)
    )
    await session.commit()
