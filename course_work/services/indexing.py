"""Indexing work: the worker that takes the indexing work of saved page versions and does it (docs/adr/0013).

The work is a row written in the transaction that writes the version (see
`course_work.services.pages`). The worker is a process of its own,
`python -m course_work.worker`; a restart of either process loses nothing.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.models import IndexingState, IndexingWork, PageVersion
from course_work.services.search_index import SearchIndex

logger = logging.getLogger(__name__)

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
                     or queued (to be tried again at `next_attempt_at`)
    failure          why it did not succeed; None when done
    next_attempt_at  when it is tried again; None unless queued
    """

    state: IndexingState
    failure: str | None = None
    next_attempt_at: datetime | None = None


class IndexingWorker:
    """Takes due indexing work, one row at a time, and does it.

    Doing the work of a page version makes the search index match the page's
    text, as `SearchIndex.sync_page` does. A failure of the wiki's own means (the
    embedding model unavailable, a timeout, the database connection lost) puts
    the work back, due again after a pause that grows from `FIRST_PAUSE` to
    `LONGEST_PAUSE`, without a limit on the attempts. A failure of the content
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
        work_id, attempts, page_id = taken
        try:
            outcome = await self._search_index.sync_page(page_id)
        except Exception as error:
            logger.exception("Indexing: the work %s for page %s will be tried again", work_id, page_id)
            return await self._finish(work_id, attempts, self._again(attempts, type(error).__name__))
        if outcome.status != "failed":
            attempt = Attempt(IndexingState.done)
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

    async def _take(self) -> tuple[UUID, int, UUID] | None:
        """Mark the due row that has waited longest as taken; its id, its attempts with this one, and its page."""
        now = self._now()
        async with self._sessions() as session:
            row = (
                await session.execute(
                    select(IndexingWork, PageVersion.page_id)
                    .join(PageVersion, PageVersion.id == IndexingWork.page_version_id)
                    .where(
                        IndexingWork.state.in_([IndexingState.queued, IndexingState.indexing]),
                        IndexingWork.due_at <= now,
                    )
                    .order_by(IndexingWork.due_at)
                    .limit(1)
                    # A row another worker is taking at this moment is left to it.
                    .with_for_update(of=IndexingWork, skip_locked=True)
                )
            ).first()
            if row is None:
                return None
            work, page_id = row
            work.state = IndexingState.indexing
            work.attempts += 1
            work.due_at = now + TAKEN_FOR
            await session.commit()
            return work.id, work.attempts, page_id

    def _again(self, attempts: int, failure: str | None) -> Attempt:
        pause = min(FIRST_PAUSE * 2 ** min(attempts - 1, 10), LONGEST_PAUSE)
        return Attempt(IndexingState.queued, failure, self._now() + pause)

    async def _finish(self, work_id: UUID, attempts: int, attempt: Attempt) -> Attempt:
        """Record the attempt, unless the row was taken again meanwhile: then the later attempt records its own."""
        values: dict = {"state": attempt.state, "failure": attempt.failure}
        if attempt.next_attempt_at is not None:
            values["due_at"] = attempt.next_attempt_at
        async with self._sessions() as session:
            await session.execute(
                update(IndexingWork)
                .where(
                    IndexingWork.id == work_id,
                    IndexingWork.attempts == attempts,
                    IndexingWork.state == IndexingState.indexing,
                )
                .values(**values)
            )
            await session.commit()
        return attempt
