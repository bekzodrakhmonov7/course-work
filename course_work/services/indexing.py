"""Indexing work: the worker that takes the indexing work of page versions and attachment versions and does
it (docs/adr/0013).

The work is a row written in the transaction that writes the version (see
`course_work.services.pages` and `course_work.services.attachments`). The worker is a process of its own,
`python -m course_work.worker`; a restart of either process loses nothing.
"""

from __future__ import annotations

import asyncio
import enum
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, Update, and_, case, exists, func, null, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from course_work.models import (
    Attachment,
    AttachmentVersion,
    IndexingWork,
    Page,
    PageChunk,
    PageVersion,
    WorkState,
    newest_version_number,
)
from course_work.services.attachments import is_searchable
from course_work.services.content_scan import Fragment, ScannedVersion, record_flag
from course_work.services.search_index import WITHOUT_EMBEDDING_MODEL, SearchIndex

logger = logging.getLogger(__name__)

# The states of work that waits for a worker or is in one's hands.
_WAITING = (WorkState.queued, WorkState.indexing)

# How long a worker has to finish the work it took; then another worker takes it again.
TAKEN_FOR = timedelta(minutes=10)
# The pause after the first attempt that did not succeed; it doubles after each
# further one, up to the longest. There is no limit on the number of attempts.
FIRST_PAUSE = timedelta(minutes=1)
LONGEST_PAUSE = timedelta(hours=1)
# How long the worker waits before looking again when nothing is due.
IDLE_SECONDS = 5


class _Abandoned(Exception):
    """The work was cancelled, or taken again, while a worker did it."""


@dataclass(frozen=True)
class Attempt:
    """What a worker did with the work it took.

    state            done, failed (the content cannot be indexed; not tried again),
                     skipped (a newer version of the page or attachment overtook it),
                     cancelled (abandoned: its page or attachment was deleted or its hub archived
                     meanwhile, and nothing was made current), held (the content scan flagged it), or queued
                     (to be tried again at `next_attempt_at`)
    failure          why it did not succeed; None unless failed or queued
    next_attempt_at  when it is tried again; None unless queued
    fragments        what the content scan matched; empty unless held
    """

    state: WorkState
    failure: str | None = None
    next_attempt_at: datetime | None = None
    fragments: tuple[Fragment, ...] = ()


class IndexingWorker:
    """Takes due indexing work, one row at a time, and does it.

    Doing the work of a page version or an attachment version makes it the
    current version of its page or attachment, with `SearchIndex.make_current`
    or `SearchIndex.make_attachment_current`, in the transaction that ends the
    work as done. Only the newest version waiting of a page or an attachment is
    indexed: work for a version that a newer one has overtaken, by waiting too
    or by having been current, ends as skipped, and that version never becomes current.

    A rebuild (`write_rebuild_work`) is work for a version that is already current: it stays
    current, answering from its old passages until the last step replaces them, and is
    skipped only once a newer version has been current.

    The text of a new version passes the content scan between extraction and embedding. Work
    for a version the scan flags ends as held, keeping each fragment the scan matched with the
    passage it stood in, and the flag is recorded as a security event; it waits, without limit,
    for a hub administrator (`approve`, `reject`). Neither a rebuild nor the work of an
    approved version is scanned.

    A failure of the wiki's own means (the embedding model unavailable, the scan's
    model unreachable or answering outside its structure, a timeout, the database
    connection lost) puts the work back, due again after
    a pause that grows from `FIRST_PAUSE` to `LONGEST_PAUSE`, without a limit
    on the attempts. A failure of the content
    itself (text that cannot be extracted, or a file that holds none) ends the work as failed at once.

    Work cancelled while a worker does it, because its page or attachment was deleted or its hub archived
    (`cancel_waiting_work`), is abandoned when the worker next looks, at the latest in the transaction that
    would end it as done: nothing of it is written and nothing made current.
    A rebuild is never cancelled: it is done for a deleted page and in an archived hub too.

    Two workers never take the same row. A row a worker took and did not finish
    within `TAKEN_FOR`, because it stopped, is taken again.

    Dependencies, handed in once:
      session_factory  opens a database session
      search_index     does the indexing
      now              the clock work is due by
    """

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        search_index: SearchIndex,
        now: Callable[[], datetime],
    ):
        self._sessions = session_factory
        self._search_index = search_index
        self._now = now

    async def step(self) -> Attempt | None:
        """Take one due row and do its work; None when nothing is due."""
        taken = await self._take()
        if taken is None:
            return None
        if isinstance(taken, Attempt):
            return taken
        work_id, attempts, page_version_id, attachment_version_id, rebuild, approved = taken
        scanned = not rebuild and not approved
        done = Attempt(WorkState.done)

        async def end_as_done(session: AsyncSession, waiting: bool) -> None:
            if (await session.execute(self._recording(work_id, attempts, done))).rowcount == 0:
                # Cancelled, or taken again, while it was done: nothing of it is written.
                raise _Abandoned()
            if waiting:
                # The version became current with no passages, its hub without its embedding model: a rebuild makes
                # them once the model is available again, tried with the usual pauses and never failing on that
                # account.
                session.add(
                    IndexingWork(
                        page_version_id=page_version_id,
                        attachment_version_id=attachment_version_id,
                        rebuild=True,
                        due_at=self._now() + FIRST_PAUSE,
                        failure=WITHOUT_EMBEDDING_MODEL,
                    )
                )

        try:
            # The version becomes current, or a rebuilt one gets its new passages, in the transaction that ends
            # the work as done.
            if page_version_id is not None:
                outcome = await self._search_index.make_current(
                    page_version_id, finish=end_as_done, rebuild=rebuild, scanned=scanned
                )
            else:
                outcome = await self._search_index.make_attachment_current(
                    attachment_version_id, finish=end_as_done, rebuild=rebuild, scanned=scanned
                )
        except _Abandoned:
            return Attempt(WorkState.cancelled)
        except Exception as error:
            logger.exception("Indexing: the work %s will be tried again", work_id)
            return await self._finish(work_id, attempts, self._again(attempts, type(error).__name__))
        if outcome.status in ("indexed", "cleared", "waiting"):
            return done
        if outcome.status in ("archived", "removed"):
            attempt = Attempt(WorkState.cancelled)
        elif outcome.status == "superseded":
            attempt = Attempt(WorkState.skipped)
        elif outcome.status == "held":
            attempt = Attempt(WorkState.held, fragments=outcome.fragments)
            await self._record_flag(page_version_id, attachment_version_id)
        elif outcome.permanent:
            attempt = Attempt(WorkState.failed, outcome.reason)
        else:
            attempt = self._again(attempts, outcome.reason)
        return await self._finish(work_id, attempts, attempt)

    async def run(self) -> None:
        """Do due work for ever, looking again every `IDLE_SECONDS` while none is due."""
        while True:
            try:
                attempt = await self.step()
            except Exception:
                # The database is out of reach: the row taken, if any, is taken again after `TAKEN_FOR`.
                logger.exception("Indexing: a step of the worker failed")
                attempt = None
            if attempt is None:
                await asyncio.sleep(IDLE_SECONDS)

    async def _take(self) -> tuple[UUID, int, UUID | None, UUID | None, bool, bool] | Attempt | None:
        """Mark the due row that has waited longest as taken; its id, its attempts with this one, its
        page version or attachment version, whether it is a rebuild, and whether its version was approved.

        Work for a version that a newer version of its page or attachment has overtaken, by
        waiting for indexing too or by having been current, ends as skipped at once; a rebuild only
        once a newer version has been current, since until then its version is the current one.
        """
        now = self._now()
        async with self._sessions() as session:
            work = await session.scalar(
                select(IndexingWork)
                .where(IndexingWork.state.in_(_WAITING), IndexingWork.due_at <= now)
                .order_by(IndexingWork.due_at)
                .limit(1)
                # A row another worker is taking at this moment is left to it.
                .with_for_update(skip_locked=True)
            )
            if work is None:
                return None
            # The versions of the same page or attachment, the one of this work among them.
            if work.page_version_id is not None:
                kind, version_id, owner = PageVersion, work.page_version_id, PageVersion.page_id
                waiting = IndexingWork.page_version_id
            else:
                kind, version_id, owner = AttachmentVersion, work.attachment_version_id, AttachmentVersion.attachment_id
                waiting = IndexingWork.attachment_version_id
            this = (await session.execute(select(owner, kind.version_number).where(kind.id == version_id))).one()
            newer_waiting = select(waiting).where(
                IndexingWork.state.in_(_WAITING), IndexingWork.rebuild.is_(False), waiting.is_not(None)
            )
            overtaken = await session.scalar(
                select(kind.id)
                .where(
                    owner == this[0],
                    kind.version_number > this[1],
                    kind.has_been_current.is_(True)
                    if work.rebuild
                    else or_(kind.has_been_current.is_(True), kind.id.in_(newer_waiting)),
                )
                .limit(1)
            )
            work.attempts += 1
            if overtaken is not None:
                work.state = WorkState.skipped
                await session.commit()
                return Attempt(WorkState.skipped)
            work.state = WorkState.indexing
            work.due_at = now + TAKEN_FOR
            await session.commit()
            return (
                work.id, work.attempts, work.page_version_id, work.attachment_version_id, work.rebuild, work.approved
            )

    async def _record_flag(self, page_version_id: UUID | None, attachment_version_id: UUID | None) -> None:
        """Record as a security event that the scan flagged the version: who saved it, and in which hub."""
        async with self._sessions() as session:
            if page_version_id is not None:
                found = (
                    await session.execute(
                        select(PageVersion.version_number, Page.id, null(), Page.hub_id, PageVersion.created_by_id)
                        .join(Page, Page.id == PageVersion.page_id)
                        .where(PageVersion.id == page_version_id)
                    )
                ).first()
            else:
                found = (
                    await session.execute(
                        select(
                            AttachmentVersion.version_number,
                            Page.id,
                            Attachment.id,
                            Page.hub_id,
                            AttachmentVersion.created_by_id,
                        )
                        .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
                        .join(Page, Page.id == Attachment.page_id)
                        .where(AttachmentVersion.id == attachment_version_id)
                    )
                ).first()
            if found is not None:
                number, page_id, attachment_id, hub_id, saved_by = found
                version = ScannedVersion(page_version_id or attachment_version_id, number, page_id, attachment_id, hub_id)
                await record_flag(session, version, saved_by)
                await session.commit()

    def _again(self, attempts: int, failure: str | None) -> Attempt:
        pause = min(FIRST_PAUSE * 2 ** min(attempts - 1, 10), LONGEST_PAUSE)
        return Attempt(WorkState.queued, failure, self._now() + pause)

    async def _finish(self, work_id: UUID, attempts: int, attempt: Attempt) -> Attempt:
        """Record the attempt, unless the row was taken again meanwhile: then the later attempt records its own."""
        async with self._sessions() as session:
            await session.execute(self._recording(work_id, attempts, attempt))
            await session.commit()
        return attempt

    @staticmethod
    def _recording(work_id: UUID, attempts: int, attempt: Attempt) -> Update:
        """The statement that records the attempt, as `_finish` says."""
        values: dict = {"state": attempt.state, "failure": attempt.failure}
        if attempt.state == WorkState.held:
            values["fragments"] = [{"fragment": f.fragment, "passage": f.passage} for f in attempt.fragments]
        if attempt.next_attempt_at is not None:
            values["due_at"] = attempt.next_attempt_at
        return (
            update(IndexingWork)
            .where(
                IndexingWork.id == work_id,
                IndexingWork.attempts == attempts,
                IndexingWork.state == WorkState.indexing,
            )
            .values(**values)
        )


# ----- for whoever deletes and restores pages and archives hubs -----


async def cancel_waiting_work(session: AsyncSession, pages: ColumnElement[bool]) -> None:
    """End as cancelled, uncommitted, the waiting work of every version of the pages `pages` selects and of their
    attachments. Work in a worker's hands is cancelled too: the worker abandons it when it next looks, and makes
    nothing current.

    A rebuild is not cancelled: it makes nothing current, only the passages of a version that already is again, and
    is done for a deleted page and in an archived hub too (`write_rebuild_work`)."""
    of_pages = select(PageVersion.id).join(Page, Page.id == PageVersion.page_id).where(pages)
    of_attachments = (
        select(AttachmentVersion.id)
        .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
        .join(Page, Page.id == Attachment.page_id)
        .where(pages)
    )
    await session.execute(
        update(IndexingWork)
        .where(
            IndexingWork.state.in_(_WAITING),
            IndexingWork.rebuild.is_(False),
            or_(IndexingWork.page_version_id.in_(of_pages), IndexingWork.attachment_version_id.in_(of_attachments)),
        )
        .values(state=WorkState.cancelled)
    )


async def queue_the_newest(
    session: AsyncSession,
    *,
    pages: ColumnElement[bool] | None = None,
    attachments: ColumnElement[bool] | None = None,
    at: datetime,
) -> None:
    """Write indexing work, uncommitted and due `at`, for the newest version of each page `pages` selects and of each
    attachment `attachments` selects (either may select by `Page` too), that is not current, not held and has no
    work waiting: so that it is scanned and becomes current like any newest version. The newest is the last version
    not rejected (`newest_version_number`).

    For restoring pages and bringing a hub back, after `cancel_waiting_work`, and for a rejection. A held version stays
    held as it was, on the "needs attention" list, without being scanned again."""
    not_to_queue = select(IndexingWork).where(IndexingWork.state.in_((WorkState.held, *_WAITING)))
    if pages is not None:
        page_versions = await session.scalars(
            select(PageVersion.id)
            .join(Page, Page.id == PageVersion.page_id)
            .where(
                pages,
                PageVersion.version_number == newest_version_number(PageVersion, Page.id),
                Page.current_version_id.is_distinct_from(PageVersion.id),
                PageVersion.id.not_in(
                    not_to_queue.with_only_columns(IndexingWork.page_version_id).where(
                        IndexingWork.page_version_id.is_not(None)
                    )
                ),
            )
        )
        session.add_all(IndexingWork(page_version_id=version_id, due_at=at) for version_id in page_versions)
    if attachments is not None:
        # A version of a type that gives no passages is current as soon as it is stored, so every one left is
        # searchable.
        attachment_versions = await session.scalars(
            select(AttachmentVersion.id)
            .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
            .join(Page, Page.id == Attachment.page_id)
            .where(
                attachments,
                AttachmentVersion.version_number == newest_version_number(AttachmentVersion, Attachment.id),
                Attachment.current_version_id.is_distinct_from(AttachmentVersion.id),
                AttachmentVersion.id.not_in(
                    not_to_queue.with_only_columns(IndexingWork.attachment_version_id).where(
                        IndexingWork.attachment_version_id.is_not(None)
                    )
                ),
            )
        )
        session.add_all(
            IndexingWork(attachment_version_id=version_id, due_at=at) for version_id in attachment_versions
        )



async def write_rebuild_work(session: AsyncSession, now: datetime, hub_id: UUID | None = None) -> int:
    """Write rebuild work for every current version of a searchable type, of the hub `hub_id` or of the whole wiki, in
    archived hubs and of deleted pages too; the number of versions. Committed by the caller.

    The worker makes each version's passages again, by its hub's embedding model, and the version stays current
    throughout: its old passages answer until the last step of its work replaces them.
    """
    of_hub = Page.hub_id == hub_id if hub_id is not None else true()
    page_versions = list(
        await session.scalars(select(Page.current_version_id).where(Page.current_version_id.is_not(None), of_hub))
    )
    attachment_versions = [
        version_id
        for version_id, content_type in await session.execute(
            select(AttachmentVersion.id, AttachmentVersion.content_type)
            .join(Attachment, Attachment.current_version_id == AttachmentVersion.id)
            .join(Page, Page.id == Attachment.page_id)
            .where(of_hub)
        )
        if is_searchable(content_type)
    ]
    session.add_all(IndexingWork(page_version_id=version_id, rebuild=True, due_at=now) for version_id in page_versions)
    session.add_all(
        IndexingWork(attachment_version_id=version_id, rebuild=True, due_at=now) for version_id in attachment_versions
    )
    return len(page_versions) + len(attachment_versions)


# ---------- index status ----------


class IndexStatus(str, enum.Enum):
    """How far a version has come on its way to being answerable (GLOSSARY "Index status"): the values editors and hub
    administrators are served."""

    queued = "queued"
    indexing = "indexing"
    done = "done"
    failed = "failed"
    # By the content scan.
    held = "held"
    rejected = "rejected"
    skipped = "skipped"
    # A version of an attachment type that gives no passages: current at once, with no work.
    not_searchable = "not_searchable"


@dataclass(frozen=True)
class VersionIndexStatus:
    """The index status of a version, read from its work.

    state            how far it has come
    version_id       the version it is the index status of, which trying it again names
    saved_at         when the version was saved
    reason           why it failed, in words its editor can act on; None unless failed
    delayed          queued or indexing after at least one attempt that did not succeed: the wiki keeps trying
    next_attempt_at  when it is tried again; None unless delayed and queued
    fragments        what the content scan matched, each with its passage; empty unless held
    note             the note of the hub administrator who rejected it; None unless rejected
    waiting_for_embedding_model
                     current with no passages, which wait for its hub's embedding model: it is then queued or
                     indexing, and delayed
    """

    state: IndexStatus
    version_id: UUID
    saved_at: datetime
    reason: str | None = None
    delayed: bool = False
    next_attempt_at: datetime | None = None
    fragments: tuple[Fragment, ...] = ()
    note: str | None = None
    waiting_for_embedding_model: bool = False


class TryAgainRefused(Exception):
    """Trying a version again was refused. `str()` of it is a message fit to show the user."""


async def index_statuses_of_pages(
    session: AsyncSession, page_ids: list[UUID]
) -> dict[UUID, dict[int, VersionIndexStatus]]:
    """The index status of every version of these pages, by page and version number."""
    return await _statuses(
        session,
        select(
            PageVersion.page_id,
            PageVersion.id,
            PageVersion.version_number,
            PageVersion.created_at,
            PageVersion.has_been_current,
            true(),
            _taken_out_of_search(PageVersion.id, Page.current_version_id, PageChunk.page_version_id, "page_version_id"),
            *_passages_waiting(PageVersion.id, Page.current_version_id, PageChunk.page_version_id, "page_version_id"),
        )
        .outerjoin(IndexingWork, and_(IndexingWork.page_version_id == PageVersion.id, IndexingWork.rebuild.is_(False)))
        .where(PageVersion.page_id.in_(page_ids)),
    )


async def index_statuses_of_attachments(
    session: AsyncSession, attachment_ids: list[UUID]
) -> dict[UUID, dict[int, VersionIndexStatus]]:
    """The index status of every version of these attachments, by attachment and version number."""
    rows = select(
        AttachmentVersion.attachment_id,
        AttachmentVersion.id,
        AttachmentVersion.version_number,
        AttachmentVersion.created_at,
        AttachmentVersion.has_been_current,
        AttachmentVersion.content_type,
        _taken_out_of_search(
            AttachmentVersion.id,
            Attachment.current_version_id,
            PageChunk.attachment_version_id,
            "attachment_version_id",
        ),
        *_passages_waiting(
            AttachmentVersion.id, Attachment.current_version_id, PageChunk.attachment_version_id, "attachment_version_id"
        ),
    )
    return await _statuses(
        session,
        rows.outerjoin(
            IndexingWork,
            and_(IndexingWork.attachment_version_id == AttachmentVersion.id, IndexingWork.rebuild.is_(False)),
        ).where(AttachmentVersion.attachment_id.in_(attachment_ids)),
    )


def _taken_out_of_search(version_id: Any, current: Any, its_passages: Any, its_work: str) -> Any:
    """Why the newest rebuild of the version failed for good, while it is current and has no passages: it became
    current while its hub was without its embedding model, and the rebuild that was to make its passages failed
    (`SearchIndex.make_current`). None otherwise, a rebuild that failed leaving its passages in search."""
    rebuild = aliased(IndexingWork)
    newest_rebuild_failure = (
        select(case((rebuild.state == WorkState.failed, func.coalesce(rebuild.failure, "")), else_=null()))
        .where(getattr(rebuild, its_work) == version_id, rebuild.rebuild.is_(True))
        .order_by(rebuild.due_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    return case((_left_with_none(version_id, current, its_passages), newest_rebuild_failure), else_=null())


def _passages_waiting(version_id: Any, current: Any, its_passages: Any, its_work: str) -> tuple[Any, Any]:
    """The state and the due time of the rebuild that waits to make the version's passages, while it is current and
    has none: it became current while its hub was without its embedding model (`SearchIndex.make_current`), and its
    passages wait for the model, after it is back too until the rebuild is done. Both None otherwise."""
    rebuild = aliased(IndexingWork)
    waiting = and_(getattr(rebuild, its_work) == version_id, rebuild.rebuild.is_(True), rebuild.state.in_(_WAITING))
    left_with_none = _left_with_none(version_id, current, its_passages)
    return tuple(
        case(
            (left_with_none, select(column).where(waiting).order_by(rebuild.due_at).limit(1).scalar_subquery()),
            else_=null(),
        )
        for column in (rebuild.state, rebuild.due_at)
    )


def _left_with_none(version_id: Any, current: Any, its_passages: Any) -> Any:
    """Whether the version is current and has no passages."""
    return and_(version_id.in_(select(current)), ~exists().where(its_passages == version_id))


def newest_number(statuses: dict[int, VersionIndexStatus]) -> int:
    """The number of the newest of the versions: the last one not rejected, or the last of all if each was."""
    return max((n for n, status in statuses.items() if status.state != IndexStatus.rejected), default=max(statuses))


def newest(statuses: dict[int, VersionIndexStatus]) -> VersionIndexStatus:
    """The index status of the newest of the versions (`newest_number`)."""
    return statuses[newest_number(statuses)]


def last_rejected(statuses: dict[int, VersionIndexStatus]) -> int | None:
    """The number of the last of the versions while a hub administrator rejected it, which its editors are told of,
    with its note, until they save again; None otherwise."""
    last = max(statuses)
    return last if statuses[last].state == IndexStatus.rejected else None


async def try_again(
    session: AsyncSession, version: PageVersion | AttachmentVersion, *, now: datetime
) -> VersionIndexStatus:
    """Write fresh work for a failed version that is still the newest of its page or attachment, due `now`, and
    commit; its index status after that. `TryAgainRefused` for any other version."""
    if isinstance(version, PageVersion):
        of_owner = (await index_statuses_of_pages(session, [version.page_id]))[version.page_id]
        work = IndexingWork(page_version_id=version.id, due_at=now)
    else:
        of_owner = (await index_statuses_of_attachments(session, [version.attachment_id]))[version.attachment_id]
        work = IndexingWork(attachment_version_id=version.id, due_at=now)
    status = of_owner[version.version_number]
    if status.state != IndexStatus.failed:
        raise TryAgainRefused("Only a version whose indexing failed can be tried again.")
    if newest_number(of_owner) != version.version_number:
        raise TryAgainRefused("A newer version has been saved since. Only the newest version can be tried again.")
    session.add(work)
    await session.commit()
    return VersionIndexStatus(IndexStatus.queued, version.id, status.saved_at)


async def _statuses(session: AsyncSession, versions: Select) -> dict[UUID, dict[int, VersionIndexStatus]]:
    """The index status of each version `versions` selects (owner, id, number, saved at, has been current, whether its
    type is searchable or its content type, `_taken_out_of_search`, `_passages_waiting`), each joined to its work, by
    owner and number. Rebuild work is not joined: a version under rebuild is current, and so done, and its rebuild
    never lets it be tried again.

    A version that has been current is done, whatever later work it has, unless it is current and was left with no
    passages: when the rebuild that was to make them failed for good (`_taken_out_of_search`) it is failed, for the
    reason of that rebuild, and work trying it again tells while it waits; while that rebuild waits
    (`_passages_waiting`) it is queued or indexing, delayed, its passages waiting for its hub's embedding model, and
    the time the rebuild is tried again its next attempt. One of a type that gives no passages is not
    searchable. Of the others, the work waiting, or else the last ended, tells. Work cancelled, because the page or
    attachment was deleted or its hub archived, tells only when no other work does: the newest version then reads
    queued, as restoring the page or bringing the hub back queues it, and an older one skipped, as a newer one
    overtook it. A held version reads held only while it is the newest (`newest_number`), and skipped once a newer
    save overtook it.
    """
    waiting_first = func.coalesce(IndexingWork.state.in_(_WAITING), False).desc()
    cancelled_last = func.coalesce(IndexingWork.state == WorkState.cancelled, False)
    rows = await session.execute(
        versions.add_columns(IndexingWork).order_by(
            waiting_first, cancelled_last, IndexingWork.due_at.desc().nulls_last()
        )
    )
    found: dict[UUID, dict[int, VersionIndexStatus]] = {}
    # By owner, the numbers of the versions that only cancelled work tells of.
    cancelled: dict[UUID, set[int]] = {}
    for owner_id, version_id, number, saved_at, been_current, searchable, taken_out, *passages_waiting, work in rows:
        rebuild_state, rebuild_due = passages_waiting
        of_owner = found.setdefault(owner_id, {})
        if number in of_owner:
            continue
        if isinstance(searchable, str):
            searchable = is_searchable(searchable)
        if not searchable:
            of_owner[number] = VersionIndexStatus(IndexStatus.not_searchable, version_id, saved_at)
        elif taken_out is not None and (work is None or work.state not in _WAITING):
            # Out of search since its rebuild failed for good; work tried again tells while it waits.
            of_owner[number] = VersionIndexStatus(IndexStatus.failed, version_id, saved_at, reason=taken_out or None)
        elif rebuild_state is not None:
            rebuild_state = WorkState(rebuild_state)
            of_owner[number] = VersionIndexStatus(
                IndexStatus(rebuild_state.value),
                version_id,
                saved_at,
                delayed=True,
                next_attempt_at=rebuild_due if rebuild_state == WorkState.queued else None,
                waiting_for_embedding_model=True,
            )
        elif (been_current and taken_out is None) or work is None:
            of_owner[number] = VersionIndexStatus(IndexStatus.done, version_id, saved_at)
        elif work.state == WorkState.cancelled:
            # Queued if it is the newest, which is known once every version is read.
            cancelled.setdefault(owner_id, set()).add(number)
            of_owner[number] = VersionIndexStatus(IndexStatus.queued, version_id, saved_at)
        else:
            of_owner[number] = _status_of(work, version_id, saved_at)
    for owner_id, of_owner in found.items():
        newest_of_owner = newest_number(of_owner)
        for number, status in of_owner.items():
            overtaken = number != newest_of_owner
            if overtaken and (number in cancelled.get(owner_id, ()) or status.state == IndexStatus.held):
                of_owner[number] = VersionIndexStatus(IndexStatus.skipped, status.version_id, status.saved_at)
    return found


def _is_delayed(work: IndexingWork) -> bool:
    # An attempt that did not succeed put the work back as queued, or left it taken by a worker that stopped.
    return (work.state == WorkState.queued and work.attempts >= 1) or (
        work.state == WorkState.indexing and work.attempts >= 2
    )


def _status_of(work: IndexingWork, version_id: UUID, saved_at: datetime) -> VersionIndexStatus:
    """The index status its work, not cancelled, tells of."""
    delayed = _is_delayed(work)
    return VersionIndexStatus(
        IndexStatus(work.state.value),
        version_id,
        saved_at,
        reason=work.failure if work.state == WorkState.failed else None,
        delayed=delayed,
        next_attempt_at=work.due_at if delayed and work.state == WorkState.queued else None,
        fragments=tuple(Fragment(**f) for f in work.fragments or ()) if work.state == WorkState.held else (),
        note=work.note if work.state == WorkState.rejected else None,
    )


# ---------- the indexing overview ----------

# Why a version is delayed when no attempt recorded a failure: a worker took it and did not finish in time.
WORKER_STOPPED = "a worker stopped before finishing"


@dataclass
class HubIndexing:
    """How far indexing has come in one hub, as the indexing overview shows it: numbers and causes only.

    waiting                  versions whose indexing waits for a worker or is in one's hands, the delayed included
    delay_reasons            why the delayed ones are, with how many versions each reason holds back
    oldest_delayed_saved_at  when the oldest delayed version was saved; None while none is delayed
    rebuild_left             current versions a rebuild still waits for
    rebuild_done             current versions of a searchable type no rebuild waits for and whose last rebuild did not
                             fail; 0 while none is in progress
    waiting_for_embedding_model
                             current versions with no passages, which wait for the hub's embedding model: they became
                             current while the hub was without it, and are counted until their rebuild is done, the
                             model back or not; never towards a rebuild
    """

    waiting: int = 0
    delay_reasons: dict[str, int] = field(default_factory=dict)
    oldest_delayed_saved_at: datetime | None = None
    rebuild_left: int = 0
    rebuild_done: int = 0
    waiting_for_embedding_model: int = 0

    @property
    def delayed(self) -> int:
        return sum(self.delay_reasons.values())


async def indexing_by_hub(session: AsyncSession) -> dict[UUID, HubIndexing]:
    """How far indexing has come in each hub that has work waiting, by hub id.

    A version is delayed as its index status says (`_is_delayed`); rebuild work counts only towards its rebuild, or,
    for a current version with no passages, towards the versions waiting for the embedding model (`_passages_waiting`).
    """
    found: dict[UUID, HubIndexing] = {}
    seen: set[tuple[bool, UUID]] = set()
    page_work = (
        select(
            Page.hub_id,
            IndexingWork,
            PageVersion.created_at,
            Page.current_version_id == PageVersion.id,
            exists().where(PageChunk.page_version_id == PageVersion.id),
        )
        .join(PageVersion, PageVersion.id == IndexingWork.page_version_id)
        .join(Page, Page.id == PageVersion.page_id)
    )
    attachment_work = (
        select(
            Page.hub_id,
            IndexingWork,
            AttachmentVersion.created_at,
            Attachment.current_version_id == AttachmentVersion.id,
            exists().where(PageChunk.attachment_version_id == AttachmentVersion.id),
        )
        .join(AttachmentVersion, AttachmentVersion.id == IndexingWork.attachment_version_id)
        .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
        .join(Page, Page.id == Attachment.page_id)
    )
    for query in (page_work, attachment_work):
        waiting_work = await session.execute(query.where(IndexingWork.state.in_(_WAITING)))
        for hub_id, work, saved_at, is_current, has_passages in waiting_work:
            # A version is counted once, whatever rows of work wait for it.
            version = (work.rebuild, work.page_version_id or work.attachment_version_id)
            if version in seen:
                continue
            seen.add(version)
            hub = found.setdefault(hub_id, HubIndexing())
            if work.rebuild and is_current and not has_passages:
                hub.waiting_for_embedding_model += 1
                continue
            if work.rebuild:
                # The rebuild of a version a newer one has replaced as current is skipped when a worker takes it.
                hub.rebuild_left += bool(is_current)
                continue
            hub.waiting += 1
            if _is_delayed(work):
                reason = work.failure or WORKER_STOPPED
                hub.delay_reasons[reason] = hub.delay_reasons.get(reason, 0) + 1
                if hub.oldest_delayed_saved_at is None or saved_at < hub.oldest_delayed_saved_at:
                    hub.oldest_delayed_saved_at = saved_at
    rebuilding = [hub_id for hub_id, hub in found.items() if hub.rebuild_left]
    if rebuilding:
        # Every current version of a searchable type is rebuilt; the ones no rebuild waits for are done, but for those
        # whose rebuild failed.
        current: dict[UUID, int] = dict(
            (
                await session.execute(
                    select(Page.hub_id, func.count())
                    .where(Page.hub_id.in_(rebuilding), Page.current_version_id.is_not(None))
                    .group_by(Page.hub_id)
                )
            ).all()
        )
        for hub_id, content_type in await session.execute(
            select(Page.hub_id, AttachmentVersion.content_type)
            .join(Attachment, Attachment.current_version_id == AttachmentVersion.id)
            .join(Page, Page.id == Attachment.page_id)
            .where(Page.hub_id.in_(rebuilding))
        ):
            current[hub_id] = current.get(hub_id, 0) + is_searchable(content_type)
        # Nor is one whose last rebuild failed, and which no rebuild waits for: it answers from its old passages. The
        # last is the one taken last, which is due last.
        last_rebuilt: dict[UUID, tuple[datetime, UUID, bool]] = {}
        for query in (page_work, attachment_work):
            for hub_id, work, _, is_current, _ in await session.execute(
                query.where(
                    Page.hub_id.in_(rebuilding),
                    IndexingWork.rebuild.is_(True),
                    IndexingWork.state.in_((WorkState.done, WorkState.failed)),
                )
            ):
                version_id = work.page_version_id or work.attachment_version_id
                if not is_current or (True, version_id) in seen:
                    continue
                if version_id not in last_rebuilt or work.due_at > last_rebuilt[version_id][0]:
                    last_rebuilt[version_id] = (work.due_at, hub_id, work.state == WorkState.failed)
        for _, hub_id, failed in last_rebuilt.values():
            current[hub_id] -= failed
        for hub_id in rebuilding:
            hub = found[hub_id]
            hub.rebuild_done = current.get(hub_id, 0) - hub.rebuild_left - hub.waiting_for_embedding_model
    return found


def delayed_too_long(by_hub: dict[UUID, HubIndexing], now: datetime, notice_minutes: int) -> bool:
    """Whether a version of any hub of `by_hub` (`indexing_by_hub`) has been delayed for longer than `notice_minutes`
    since its save, so that the notice is due."""
    delayed_since = [hub.oldest_delayed_saved_at for hub in by_hub.values() if hub.oldest_delayed_saved_at]
    return bool(delayed_since) and now - min(delayed_since) > timedelta(minutes=notice_minutes)


async def hurry_delayed_work(session: AsyncSession, now: datetime) -> int:
    """Make every delayed row of work across the wiki due `now`, rebuilds included, and commit; how many rows.

    For when the cause of the delays is repaired: the work is tried again without waiting out the pause."""
    hurried = await session.execute(
        update(IndexingWork)
        .where(IndexingWork.state == WorkState.queued, IndexingWork.attempts >= 1, IndexingWork.due_at > now)
        .values(due_at=now)
    )
    await session.commit()
    return hurried.rowcount
