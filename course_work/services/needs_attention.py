"""The "needs attention" list of a hub: its failed and held versions, for its hub administrators (FR-08).

A version is on the list while its index status is failed or held and it is the newest of its page or attachment, on
a page that is not deleted. A hub administrator may take a failed one off; its status stays failed, and it is on the
list again only once its work fails again, after it was tried again. A held one is approved or rejected, as a whole:
approving puts its work back in the queue, to resume at embedding unscanned, and the version becomes current as
usual; rejecting withdraws it, and it never becomes current. Each decision is recorded as a security event.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Update, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import (
    PAGE,
    Attachment,
    AttachmentVersion,
    IndexingWork,
    Page,
    PageVersion,
    User,
    WorkState,
    newest_version_number,
)
from course_work.services.content_scan import Fragment, ScannedVersion, record_decision
from course_work.services.indexing import (
    IndexStatus,
    index_statuses_of_attachments,
    index_statuses_of_pages,
    newest_number,
    queue_the_newest,
)


@dataclass(frozen=True)
class Entry:
    """A failed or held version on the list.

    version_id       of the page version or the attachment version
    attachment_id    and attachment_name: None for a page version
    saved_by         None when that user is gone
    state            failed or held
    reason           why it failed; None for a held version
    fragments        what the content scan matched; empty for a failed version
    """

    page_id: UUID
    page_title: str
    attachment_id: UUID | None
    attachment_name: str | None
    version_id: UUID
    version_number: int
    saved_by: User | None
    saved_at: datetime
    state: IndexStatus
    reason: str | None
    fragments: tuple[Fragment, ...]


class NotOnTheList(Exception):
    """The version is not on the hub's list."""


class Overtaken(Exception):
    """The held version is no longer the newest of its page or attachment: a newer save overtook it."""


async def needs_attention(session: AsyncSession, hub_id: UUID) -> list[Entry]:
    """The hub's list, newest saved first."""
    in_hub = and_(Page.hub_id == hub_id, Page.deletion_id.is_(None))
    # A version is among those that may be on the list while a failure of its work has not been taken off, or while
    # its work is held; its index status decides. A rebuild that fails leaves its version current and done, unless it
    # took the version out of search (`indexing.index_statuses_of_pages`).
    failures = select(IndexingWork).where(
        or_(
            and_(IndexingWork.state == WorkState.failed, IndexingWork.taken_off_the_list.is_(False)),
            IndexingWork.state == WorkState.held,
        )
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

    on_the_list = (IndexStatus.failed, IndexStatus.held)
    entries = []
    for version, title, user in page_versions:
        statuses = of_pages[version.page_id]
        status = statuses[version.version_number]
        if status.state in on_the_list and version.version_number == newest_number(statuses):
            entries.append(
                Entry(version.page_id, title, None, None, version.id, version.version_number, user, status.saved_at,
                      status.state, status.reason, status.fragments)
            )
    for version, attachment, title, user in attachment_versions:
        statuses = of_attachments[attachment.id]
        status = statuses[version.version_number]
        if status.state in on_the_list and version.version_number == newest_number(statuses):
            entries.append(
                Entry(attachment.page_id, title, attachment.id, attachment.filename, version.id,
                      version.version_number, user, status.saved_at, status.state, status.reason, status.fragments)
            )
    return sorted(entries, key=lambda entry: entry.saved_at, reverse=True)


async def take_off_the_list(session: AsyncSession, hub_id: UUID, version_id: UUID) -> None:
    """Take the failed version off the hub's list, and commit; its index status stays failed. `NotOnTheList` unless
    it is on the list as failed."""
    await _on_the_list(session, hub_id, version_id, IndexStatus.failed)
    await session.execute(
        update(IndexingWork)
        .where(
            IndexingWork.state == WorkState.failed,
            or_(IndexingWork.page_version_id == version_id, IndexingWork.attachment_version_id == version_id),
        )
        .values(taken_off_the_list=True)
    )
    await session.commit()


async def approve(session: AsyncSession, hub_id: UUID, version_id: UUID, *, by: User, now: datetime) -> None:
    """Approve the held version as a whole, and commit: its work is due `now` again, to resume at embedding without
    being scanned, and its fragments are approved for its page or attachment, so that they hold no later version of
    it. `Overtaken` if a newer save overtook it, and nothing is approved; `NotOnTheList` unless it is on the list as
    held."""
    try:
        entry = await _on_the_list(session, hub_id, version_id, IndexStatus.held)
    except NotOnTheList:
        if await _is_held_in(session, hub_id, version_id):
            raise Overtaken() from None
        raise
    # The fragments stay on the work, and its being approved approves them (`SearchIndex.make_current`).
    await session.execute(
        _held_work_of(version_id).values(state=WorkState.queued, approved=True, attempts=0, due_at=now)
    )
    await record_decision(session, _scanned(entry, hub_id), approved=True, by=by)
    await session.commit()


async def reject(
    session: AsyncSession, hub_id: UUID, version_id: UUID, note: str | None, *, by: User, now: datetime
) -> None:
    """Reject the held version as a whole, with `note` to its editor, and commit: it never becomes current. The newest
    version of its page or attachment is then the last one not rejected, which a page's editors are served and edit
    from; unless it is current or held, or work for it waits, work for it is written with the rejection, so that it
    becomes current like any newest version. `NotOnTheList` unless it is on the list as held."""
    entry = await _on_the_list(session, hub_id, version_id, IndexStatus.held)
    await session.execute(_held_work_of(version_id).values(state=WorkState.rejected, note=note))
    if entry.attachment_id is not None:
        await queue_the_newest(session, attachments=Attachment.id == entry.attachment_id, at=now)
    else:
        await queue_the_newest(session, pages=Page.id == entry.page_id, at=now)
        newest_number = newest_version_number(PAGE, entry.page_id)
        newest = await session.scalar(
            select(PageVersion).where(PageVersion.page_id == entry.page_id, PageVersion.version_number == newest_number)
        )
        await session.execute(
            update(PageVersion)
            .where(PageVersion.page_id == entry.page_id)
            .values(is_latest=func.coalesce(PageVersion.version_number == newest_number, False))
        )
        # Not a change of the page: it keeps its place among the recently changed.
        await session.execute(
            update(Page)
            .where(Page.id == entry.page_id)
            .values(content=newest.content if newest is not None else "", updated_at=Page.updated_at)
        )
    await record_decision(session, _scanned(entry, hub_id), approved=False, by=by)
    await session.commit()


async def _on_the_list(session: AsyncSession, hub_id: UUID, version_id: UUID, state: IndexStatus) -> Entry:
    """The version's entry on the hub's list, as `state`; `NotOnTheList` otherwise."""
    for entry in await needs_attention(session, hub_id):
        if entry.version_id == version_id and entry.state == state:
            return entry
    raise NotOnTheList()


async def _is_held_in(session: AsyncSession, hub_id: UUID, version_id: UUID) -> bool:
    """Whether the version's work is held, on a page of the hub that is not deleted, whether it is the newest of its
    page or attachment or not."""
    held = await session.scalar(
        select(IndexingWork.id)
        .outerjoin(PageVersion, PageVersion.id == IndexingWork.page_version_id)
        .outerjoin(AttachmentVersion, AttachmentVersion.id == IndexingWork.attachment_version_id)
        .outerjoin(Attachment, Attachment.id == AttachmentVersion.attachment_id)
        .join(Page, Page.id == func.coalesce(PageVersion.page_id, Attachment.page_id))
        .where(
            IndexingWork.state == WorkState.held,
            or_(IndexingWork.page_version_id == version_id, IndexingWork.attachment_version_id == version_id),
            Page.hub_id == hub_id,
            Page.deletion_id.is_(None),
        )
        .limit(1)
    )
    return held is not None


def _held_work_of(version_id: UUID) -> Update:
    """The statement that changes the held work of the version."""
    return update(IndexingWork).where(
        IndexingWork.state == WorkState.held,
        or_(IndexingWork.page_version_id == version_id, IndexingWork.attachment_version_id == version_id),
    )


def _scanned(entry: Entry, hub_id: UUID) -> ScannedVersion:
    return ScannedVersion(entry.version_id, entry.version_number, entry.page_id, entry.attachment_id, hub_id)
