"""Indexing work: the worker that takes the indexing work of page versions and attachment versions and does
it (docs/adr/0013).

The work is a row written in the transaction that writes the version (see
`course_work.services.pages` and `course_work.services.attachments`). The worker is a process of its own,
`python -m course_work.worker`; a restart of either process loses nothing.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Update, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.models import Attachment, AttachmentVersion, IndexingState, IndexingWork, Page, PageVersion
from course_work.services.attachments import is_searchable
from course_work.services.search_index import SearchIndex

logger = logging.getLogger(__name__)

# The states of work that waits for a worker or is in one's hands.
_WAITING = (IndexingState.queued, IndexingState.indexing)

# How long a worker has to finish the work it took; then another worker takes it again.
TAKEN_FOR = timedelta(minutes=10)
# The pause after the first attempt that did not succeed; it doubles after each
# further one, up to the longest. There is no limit on the number of attempts.
FIRST_PAUSE = timedelta(minutes=1)
LONGEST_PAUSE = timedelta(hours=1)
# How long the worker waits before looking again when nothing is due.
IDLE_SECONDS = 5


@dataclass(frozen=True)
class Attempt:
    """What a worker did with the work it took.

    state            done, failed (the content cannot be indexed; not tried again),
                     skipped (a newer version of the page or attachment overtook it), or queued
                     (to be tried again at `next_attempt_at`)
    failure          why it did not succeed; None unless failed or queued
    next_attempt_at  when it is tried again; None unless queued
    """

    state: IndexingState
    failure: str | None = None
    next_attempt_at: datetime | None = None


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

    A failure of the wiki's own means (the embedding model unavailable, a
    timeout, the database connection lost) puts the work back, due again after
    a pause that grows from `FIRST_PAUSE` to `LONGEST_PAUSE`, without a limit
    on the attempts. A failure of the content
    itself (text that cannot be extracted) ends the work as failed at once.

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
        work_id, attempts, page_version_id, attachment_version_id, rebuild = taken
        done = Attempt(IndexingState.done)

        async def end_as_done(session: AsyncSession) -> None:
            await session.execute(self._recording(work_id, attempts, done))

        try:
            # The version becomes current, or a rebuilt one gets its new passages, in the transaction that ends
            # the work as done.
            if page_version_id is not None:
                outcome = await self._search_index.make_current(page_version_id, finish=end_as_done, rebuild=rebuild)
            else:
                outcome = await self._search_index.make_attachment_current(
                    attachment_version_id, finish=end_as_done, rebuild=rebuild
                )
        except Exception as error:
            logger.exception("Indexing: the work %s will be tried again", work_id)
            return await self._finish(work_id, attempts, self._again(attempts, type(error).__name__))
        if outcome.status in ("indexed", "cleared"):
            return done
        if outcome.status == "superseded":
            attempt = Attempt(IndexingState.skipped)
        elif outcome.status != "failed":
            attempt = done
        elif outcome.permanent:
            attempt = Attempt(IndexingState.failed, outcome.reason)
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

    async def _take(self) -> tuple[UUID, int, UUID | None, UUID | None, bool] | Attempt | None:
        """Mark the due row that has waited longest as taken; its id, its attempts with this one, its
        page version or attachment version, and whether it is a rebuild.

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
            newer_waiting = select(waiting).where(IndexingWork.state.in_(_WAITING), waiting.is_not(None))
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
                work.state = IndexingState.skipped
                await session.commit()
                return Attempt(IndexingState.skipped)
            work.state = IndexingState.indexing
            work.due_at = now + TAKEN_FOR
            await session.commit()
            return work.id, work.attempts, work.page_version_id, work.attachment_version_id, work.rebuild

    def _again(self, attempts: int, failure: str | None) -> Attempt:
        pause = min(FIRST_PAUSE * 2 ** min(attempts - 1, 10), LONGEST_PAUSE)
        return Attempt(IndexingState.queued, failure, self._now() + pause)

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
        if attempt.next_attempt_at is not None:
            values["due_at"] = attempt.next_attempt_at
        return (
            update(IndexingWork)
            .where(
                IndexingWork.id == work_id,
                IndexingWork.attempts == attempts,
                IndexingWork.state == IndexingState.indexing,
            )
            .values(**values)
        )


async def write_rebuild_work(session: AsyncSession, now: datetime) -> int:
    """Write rebuild work for every current version of a searchable type, in archived hubs and of deleted
    pages too; the number of versions. Committed by the caller.

    The worker makes each version's passages again, and the version stays current throughout: its old
    passages answer until the last step of its work replaces them.
    """
    page_versions = list(
        await session.scalars(select(Page.current_version_id).where(Page.current_version_id.is_not(None)))
    )
    attachment_versions = [
        version_id
        for version_id, content_type in await session.execute(
            select(AttachmentVersion.id, AttachmentVersion.content_type).join(
                Attachment, Attachment.current_version_id == AttachmentVersion.id
            )
        )
        if is_searchable(content_type)
    ]
    session.add_all(IndexingWork(page_version_id=version_id, rebuild=True, due_at=now) for version_id in page_versions)
    session.add_all(
        IndexingWork(attachment_version_id=version_id, rebuild=True, due_at=now) for version_id in attachment_versions
    )
    return len(page_versions) + len(attachment_versions)
