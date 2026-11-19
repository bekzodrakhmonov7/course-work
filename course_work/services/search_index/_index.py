"""The search index: the searchable record of every hub's content, kept as passages."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.models import Attachment, ChunkSourceType, Hub, Page, PageChunk
from course_work.services.attachments import is_searchable

from ._extractor import ExtractionError
from ._ranking import Passage, joined_by_place, nearest_passages, passages_holding_words
from ._vectors import pad_vector
from ._words import words

logger = logging.getLogger(__name__)

CANDIDATES = 20  # the best passages of each search that go into the joining
PASSAGES_GIVEN = 8  # the passages a search returns, and the assistant is given


@dataclass(frozen=True)
class SyncOutcome:
    """What a sync did to the index.

    indexed     the passages were replaced with `passages` new ones
    cleared     the content has no text; its passages were removed
    removed     the page or attachment no longer exists; its passages were removed
    superseded  the page was saved again, or the attachment gained a newer version,
                while this sync ran; nothing was written, the sync scheduled by
                that save or upload will write
    failed      extraction, the embedding provider or the download failed (see
                `reason`); the passages already in the index were kept
    archived    the hub is archived; nothing was written, the passages already
                in the index were kept
    """

    status: Literal["indexed", "cleared", "removed", "superseded", "failed", "archived"]
    passages: int = 0
    reason: str | None = None


@dataclass(frozen=True)
class PageRebuild:
    """The result of rebuilding one page and its attachments."""

    page_id: UUID
    ok: bool
    passages: int = 0
    error: str | None = None


class _SyncFailed(Exception):
    """An expected failure inside a sync; becomes a `failed` outcome."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class SearchIndex:
    """Keeps passages in step with pages and attachments, and finds them.

    Call `sync_page` / `sync_attachment` after the change is committed (a
    background task is the usual place): each makes the index match what is
    stored now, so the same call serves create, save, restore and delete. Sync
    never raises for extraction, provider or storage failures; it returns a
    `failed` outcome, logs it, and leaves the existing passages in place.

    The index opens its own database sessions. It does not check access:
    `search` looks in exactly the hubs it is given (see docs/adr/0002).

    Dependencies, handed in once:
      session_factory  opens a database session
      extractor        `.html(html, title)` and `.file(bytes, content_type, filename)`
                       return passage texts and raise ExtractionError
      embeddings       returns the embedding model, or None when none is configured
      storage          the attachment storage (`.download_file(path)`)
    """

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        extractor: Any,
        embeddings: Callable[[], Any | None],
        storage: Any,
    ):
        self._sessions = session_factory
        self._extractor = extractor
        self._embeddings = embeddings
        self._storage = storage

    # ----- keeping the index in step with content -----

    async def sync_page(self, page_id: UUID) -> SyncOutcome:
        """Make the index match the page's current title and text.

        Covers the page's own text only; its attachments are synced one by one
        with `sync_attachment`. If the page is gone, every passage that belonged
        to it (attachments included) is removed.

        In an archived hub nothing is written: work that was waiting when the
        hub was archived does nothing, and whoever brings the hub back syncs
        its pages and attachments again.
        """
        return await _outcome("page", page_id, self._sync_page(page_id, skip_archived=True))

    async def sync_attachment(self, attachment_id: UUID) -> SyncOutcome:
        """Make the index match the attachment's file, or forget it if it is gone.

        In an archived hub nothing is written, as with `sync_page`.
        """
        return await _outcome(
            "attachment", attachment_id, self._sync_attachment(attachment_id, skip_archived=True)
        )

    async def rebuild(self) -> list[PageRebuild]:
        """Sync every page and every attachment; one page failing does not stop the rest.

        Archived hubs are rebuilt like the others, so that a hub brought back
        is answerable at once.
        """
        async with self._sessions() as session:
            page_ids = list(await session.scalars(select(Page.id).order_by(Page.created_at)))
            attachments: dict[UUID, list[UUID]] = {}
            for attachment_id, page_id in await session.execute(select(Attachment.id, Attachment.page_id)):
                attachments.setdefault(page_id, []).append(attachment_id)

        results = []
        for page_id in page_ids:
            try:
                outcomes = [await _outcome("page", page_id, self._sync_page(page_id, skip_archived=False))]
                for attachment_id in attachments.get(page_id, []):
                    outcomes.append(
                        await _outcome(
                            "attachment", attachment_id, self._sync_attachment(attachment_id, skip_archived=False)
                        )
                    )
            except Exception:
                logger.exception("Search index: rebuild failed for page %s", page_id)
                results.append(PageRebuild(page_id, ok=False, error="internal error"))
                continue
            failures = [o.reason for o in outcomes if o.status == "failed"]
            results.append(
                PageRebuild(
                    page_id,
                    ok=not failures,
                    passages=sum(o.passages for o in outcomes),
                    error="; ".join(failures) or None,
                )
            )
        return results

    # ----- finding passages -----

    async def search(self, question: str, hub_ids: Iterable[UUID], limit: int = PASSAGES_GIVEN) -> list[Passage]:
        """The `limit` best passages within `hub_ids` by meaning and by words together, best first.

        Both searches get `question` as it is; the `CANDIDATES` best of each are
        joined by place (`_ranking.joined_by_place`). Each passage tells its place
        in each list. The caller decides which hubs the asker may read. Returns
        nothing for an empty hub set or when no embedding model is configured.
        Unlike sync, a provider or database error here is raised, so nothing is
        ever given from word search alone: the caller must be able to tell
        "nothing relevant" from "could not look".
        """
        hub_ids = list(hub_ids)
        query = await self._query(question, hub_ids)
        if query is None:
            return []
        async with self._sessions() as session:
            by_meaning = await nearest_passages(session, hub_ids, *query, CANDIDATES)
            by_words = await passages_holding_words(session, hub_ids, words(question), query[1], CANDIDATES)
        return joined_by_place(by_meaning, by_words, limit)

    async def meaning_search(self, question: str, hub_ids: Iterable[UUID], limit: int) -> list[Passage]:
        """The `limit` passages nearest in meaning to `question` within `hub_ids`, nearest first.

        Returns nothing for an empty hub set or when no embedding model is
        configured; a provider or database error is raised.
        """
        hub_ids = list(hub_ids)
        query = await self._query(question, hub_ids)
        if query is None:
            return []
        async with self._sessions() as session:
            return await nearest_passages(session, hub_ids, *query, limit)

    async def word_search(self, question: str, hub_ids: Iterable[UUID], limit: int) -> list[Passage]:
        """Up to `limit` passages within `hub_ids` that hold at least one word of `question`, best first.

        A word few passages of its hub hold counts for more than one many hold
        (`_ranking.passages_holding_words`).

        Words are made by the same rule that made the passages' words when they
        were indexed (`words`). Only the text of passages is looked at, never a
        page's title or a file's name. It covers the same passages as the search
        by meaning, so the question is embedded to learn which embedding model's
        passages those are, and nothing is found without an embedding model. The
        passages carry no distance.
        """
        hub_ids, question_words = list(hub_ids), words(question)
        query = await self._query(question, hub_ids) if question_words else None
        if query is None:
            return []
        async with self._sessions() as session:
            return await passages_holding_words(session, hub_ids, question_words, query[1], limit)

    async def _query(self, question: str, hub_ids: list[UUID]) -> tuple[list[float], int] | None:
        """The question's vector and its real length; None for an empty hub set or with no embedding model."""
        model = self._embeddings()
        if not hub_ids or model is None:
            return None
        raw_vector = await model.aembed_query(question)
        # Stored vectors are padded to one width and remember their real length,
        # so the query is padded the same way and matched on its real length.
        return pad_vector(raw_vector), len(raw_vector)

    # ----- implementation -----

    # `_sync_page` and `_sync_attachment` raise `_SyncFailed`, which `_outcome`
    # turns into a `failed` outcome. With `skip_archived` they write nothing in
    # an archived hub; the hub is asked about again just before writing, since
    # it may be archived while the text is extracted and embedded.

    async def _sync_page(self, page_id: UUID, *, skip_archived: bool) -> SyncOutcome:
        whole_page = PageChunk.page_id == page_id
        async with self._sessions() as session:
            page = await session.get(Page, page_id)
            if page is None:
                return await self._forget(session, whole_page)
            if skip_archived and await _hub_is_archived(session, page.hub_id):
                return SyncOutcome("archived")
            title, content, hub_id = page.title, page.content, page.hub_id

        texts = await self._extract(self._extractor.html, content, title)
        vectors, dimension = await self._embed(texts)

        async with self._sessions() as session:
            page = await session.get(Page, page_id)
            if page is None:
                return await self._forget(session, whole_page)
            if (page.title, page.content) != (title, content):
                return SyncOutcome("superseded")
            if skip_archived and await _hub_is_archived(session, hub_id):
                return SyncOutcome("archived")
            return await self._replace(
                session,
                (whole_page, PageChunk.source_type == ChunkSourceType.page),
                [
                    PageChunk(
                        page_id=page_id,
                        hub_id=hub_id,
                        chunk_index=position,
                        content=passage_text,
                        words=words(passage_text),
                        source_type=ChunkSourceType.page,
                        embedding=vector,
                        dimension=dimension,
                    )
                    for position, (passage_text, vector) in enumerate(zip(texts, vectors))
                ],
            )

    async def _sync_attachment(self, attachment_id: UUID, *, skip_archived: bool) -> SyncOutcome:
        of_attachment = PageChunk.attachment_id == attachment_id
        async with self._sessions() as session:
            attachment = await session.get(Attachment, attachment_id)
            page = await session.get(Page, attachment.page_id) if attachment else None
            if attachment is None or page is None:
                return await self._forget(session, of_attachment)
            if skip_archived and await _hub_is_archived(session, page.hub_id):
                return SyncOutcome("archived")
            page_id, hub_id, version_id = page.id, page.hub_id, attachment.current_version_id

        # The passages come from the attachment's current version; a type that
        # is not searchable (the table of attachment types says which) gives none.
        texts = await self._read_attachment(attachment) if is_searchable(attachment.content_type) else []
        vectors, dimension = await self._embed(texts)

        async with self._sessions() as session:
            # Locked as an upload locks it, until the passages are committed: a version being written
            # now is either committed before this check, and supersedes this sync, or waits for it.
            attachment = await session.get(Attachment, attachment_id, with_for_update=True)
            if attachment is None:
                return await self._forget(session, of_attachment)
            if attachment.current_version_id != version_id:
                return SyncOutcome("superseded")
            if skip_archived and await _hub_is_archived(session, hub_id):
                return SyncOutcome("archived")
            return await self._replace(
                session,
                (of_attachment,),
                [
                    PageChunk(
                        page_id=page_id,
                        hub_id=hub_id,
                        chunk_index=position,
                        content=passage_text,
                        words=words(passage_text),
                        source_type=ChunkSourceType.attachment,
                        attachment_id=attachment_id,
                        attachment_version_id=version_id,
                        embedding=vector,
                        dimension=dimension,
                    )
                    for position, (passage_text, vector) in enumerate(zip(texts, vectors))
                ],
            )

    async def _read_attachment(self, attachment: Attachment) -> list[str]:
        try:
            data = await self._storage.download_file(attachment.storage_path)
        except Exception as exc:
            raise _SyncFailed(f"download failed ({type(exc).__name__})") from exc
        return await self._extract(self._extractor.file, data, attachment.content_type, attachment.filename)

    async def _extract(self, extract: Callable[..., list[str]], *args: Any) -> list[str]:
        # Docling is synchronous and slow to warm up; run it off the event loop
        # so other requests are served meanwhile.
        try:
            return await asyncio.to_thread(extract, *args)
        except ExtractionError as exc:
            raise _SyncFailed(str(exc)) from exc

    async def _embed(self, texts: list[str]) -> tuple[list[list[float]], int]:
        """Padded vectors for `texts` and their real length; nothing to embed gives ([], 0)."""
        if not texts:
            return [], 0
        model = self._embeddings()
        if model is None:
            raise _SyncFailed("no embedding model configured")
        try:
            vectors = await model.aembed_documents(texts)
        except Exception as exc:
            raise _SyncFailed(f"embedding provider failed ({type(exc).__name__})") from exc
        if len(vectors) != len(texts):
            raise _SyncFailed(f"embedding provider returned {len(vectors)} vectors for {len(texts)} passages")
        return [pad_vector(vector) for vector in vectors], len(vectors[0])

    async def _replace(self, session: AsyncSession, scope: tuple, passages: list[PageChunk]) -> SyncOutcome:
        """Swap the passages in `scope` for `passages` in one transaction."""
        await session.execute(delete(PageChunk).where(*scope))
        session.add_all(passages)
        try:
            await session.commit()
        except IntegrityError:
            # The page or attachment was deleted between the check and the
            # commit; the database has already dropped its passages.
            await session.rollback()
            return SyncOutcome("removed")
        return SyncOutcome("indexed", passages=len(passages)) if passages else SyncOutcome("cleared")

    async def _forget(self, session: AsyncSession, scope: Any) -> SyncOutcome:
        await session.execute(delete(PageChunk).where(scope))
        await session.commit()
        return SyncOutcome("removed")


async def _hub_is_archived(session: AsyncSession, hub_id: UUID) -> bool:
    # Read from the hub's row: the index does not depend on the request-level
    # module `course_work.archived_hubs`, which raises HTTPException (docs/adr/0002).
    hub = await session.get(Hub, hub_id)
    return hub is not None and hub.archived_at is not None


async def _outcome(kind: str, subject_id: UUID, sync: Awaitable[SyncOutcome]) -> SyncOutcome:
    """The outcome of `sync`; an expected failure inside it is logged and becomes a `failed` outcome."""
    try:
        return await sync
    except _SyncFailed as failure:
        logger.warning(
            "Search index: %s %s not synced, existing passages kept: %s",
            kind,
            subject_id,
            failure.reason,
            exc_info=failure.__cause__,
        )
        return SyncOutcome("failed", reason=failure.reason)
