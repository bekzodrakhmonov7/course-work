"""The search index: the searchable record of every hub's content, kept as passages."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal, NamedTuple
from uuid import UUID

from sqlalchemy import ColumnElement, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.database import act_for, asking_in
from course_work.models import (
    Attachment,
    AttachmentVersion,
    ChunkSourceType,
    Hub,
    IndexingWork,
    Page,
    PageChunk,
    PageVersion,
)
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import Choice, ModelGiver, ModelRefused
from course_work.services.ai.providers import Location
from course_work.services.attachments import is_searchable
from course_work.services.content_scan import Fragment, ask_the_model, not_approved, scan
from course_work.settings_for_tests import NONE, SettingsForTests

from ._extractor import ExtractionError
from ._ranking import Found, Passage, joined_by_place, nearest_passages, passages_holding_words
from ._vectors import pad_vector
from ._words import words

logger = logging.getLogger(__name__)

# Why the indexing of a version whose text cannot be read, or of a file that holds none, failed, in words its editor
# can act on.
UNREADABLE_FILE = (
    "The file could not be read. It may be damaged or protected by a password: "
    "upload a copy that opens on your computer as a new version."
)
NO_TEXT_IN_FILE = (
    "The file holds no text to search: it may be a scan or a picture of a page. "
    "Upload a copy whose text can be selected as a new version."
)
UNREADABLE_PAGE = (
    "The text of this version could not be read. Save the page again, "
    "and if it fails again, tell a system administrator."
)
# Why the passages of a version wait: its hub is without its embedding model (GLOSSARY "Hub without its embedding
# model").
WITHOUT_EMBEDDING_MODEL = "the hub's embedding model is unavailable"

CANDIDATES = 20  # the best passages of each search that go into the joining
PASSAGES_GIVEN = 8  # the passages a search returns, and the assistant is given
# How many passages are sent in one request to the embedding model, and to the scan's model; the module that gives a
# model is asked before each (docs/adr/0017).
EMBEDDING_BATCH = 32
SCAN_BATCH = 8


@dataclass(frozen=True)
class SyncOutcome:
    """What a sync did to the index.

    indexed     the passages were replaced with `passages` new ones
    cleared     the page version has no text; its passages were removed (a file
                of a searchable type with no text is a permanent `failed`)
    removed     the version, its page or its attachment no longer exists; its
                passages went with it
    superseded  a newer version of the page or the attachment became current
                while this sync ran; nothing was written
    failed      extraction, the embedding provider or the download failed (see
                `reason`); the passages already in the index were kept.
                `permanent` when the content itself cannot be read, so that
                trying again cannot help
    archived    the hub is archived; nothing was written, the passages already
                in the index were kept
    held        the content scan flagged the text (see `fragments`); nothing
                was written, the passages already in the index were kept.
                The scan's model unreachable, or answering outside its
                structure, is a `failed` outcome that is not `permanent`
    """

    status: Literal["indexed", "cleared", "removed", "superseded", "failed", "archived", "held"]
    passages: int = 0
    reason: str | None = None
    permanent: bool = False
    fragments: tuple[Fragment, ...] = ()


class _Query(NamedTuple):
    """A question in searchable form: its vector padded to the stored width, its real length, and the embedding model
    that made it with its closeness limit and its provider's location."""

    vector: list[float]
    dimension: int
    model: Choice
    closeness_limit: float | None
    location: Location


class QuestionNotEmbedded(Exception):
    """The hubs' embedding model failed to turn a question into searchable form. `str()` names the type of its failure
    only, and nothing of the provider's is chained to it: its message may quote what it was sent, its key included.
    `location` is where the model's provider runs, where the question was sent (FR-19)."""

    def __init__(self, message: str, location: Location):
        super().__init__(message)
        self.location = location


class _SyncFailed(Exception):
    """An expected failure inside a sync; becomes a `failed` outcome."""

    def __init__(self, reason: str, *, permanent: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.permanent = permanent


class _WithoutEmbeddingModel(_SyncFailed):
    """The hub's embedding model is not given: the hub is without it. Transient, never permanent."""


class SearchIndex:
    """Keeps passages in step with pages and attachments, and finds them.

    The indexing worker calls `make_current` for a page version and
    `make_attachment_current` for an attachment version, which makes the
    version its page's or attachment's current version (docs/adr/0005). None
    of them raises for extraction, provider or storage failures; each returns a
    `failed` outcome, logs it, and leaves the existing passages in place.

    Only passages of current versions are found, so a question is answered
    from one version of a page's text or of an attachment: never from two, and
    never from none while it has a current version.

    The index opens its own database sessions. It does not check access:
    `search` looks in exactly the hubs it is given (see docs/adr/0002).

    Dependencies, handed in once:
      session_factory  opens a database session
      extractor        `.html(html)` and `.file(bytes, content_type, filename)`
                       return passage texts and raise ExtractionError
      model_giver      the module that gives a model: asked for the hub's embedding model and its answering model,
                       which makes the scan, immediately before each request to them
      storage          the attachment storage (`.download_file(path)`)
      settings_for_tests  those of the four settings for tests only that are on (course_work/settings_for_tests.py):
                       here the content scan off, `search` without the hub filter, and `search` by meaning only;
                       none unless given
    """

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        extractor: Any,
        model_giver: ModelGiver,
        storage: Any,
        settings_for_tests: SettingsForTests = NONE,
    ):
        self._sessions = session_factory
        self._for_tests = settings_for_tests
        self._extractor = extractor
        self._model_giver = model_giver
        self._storage = storage

    # ----- keeping the index in step with content -----

    async def make_current(
        self,
        version_id: UUID,
        *,
        finish: Callable[[AsyncSession], Awaitable[Any]] | None = None,
        rebuild: bool = False,
        scanned: bool = False,
    ) -> SyncOutcome:
        """Index the page version and make it its page's current version.

        Covers the page's own text only, never its title; each attachment's
        versions are made current with `make_attachment_current`. The last step is one
        transaction: the passages of the page's previous current version are
        deleted, the version's own inserted, the page's pointer moved to it, the
        version marked as having been current, and `finish(session)`, if
        given, awaited for the caller to write what goes with it (the worker ends
        its work there).

        A version older than one that became current meanwhile is `superseded`:
        nothing is written, and it never becomes current. In an archived hub
        nothing is written: work that was waiting when the hub was archived does
        nothing, and bringing the hub back writes indexing work for its pages
        and attachments.

        A `rebuild` is of a version that is already current, which stays so: its
        passages are made again and replace the old ones in the last step, in an
        archived hub too, so that the hub brought back answers at once.

        With `scanned`, the text passes the content scan between extraction and
        embedding, both its patterns and its model, but only the passages whose
        text is not among the current version's passages: text the scan flags is
        `held`, and nothing is written (unless the content scan is off, a setting for tests only). A fragment a hub administrator approved
        for the page, at an earlier version of it, does not hold it, whichever
        part of the scan found it. While the scan's model cannot be reached, or
        answers outside its structure, the outcome is a `failed` one that is not
        `permanent`: the version waits, and is never made current unscanned.

        In a hub without its embedding model the outcome is a `failed` one that
        is not `permanent`, for a new version and a rebuild alike: the version
        waits and the current one keeps its passages, so that the page never
        leaves search (FR-08). The passages are never made by another model.
        """
        return await _outcome(
            "page version",
            version_id,
            self._make_current(version_id, skip_archived=not rebuild, scanned=self._scans(scanned), finish=finish),
        )

    async def make_attachment_current(
        self,
        version_id: UUID,
        *,
        finish: Callable[[AsyncSession], Awaitable[Any]] | None = None,
        rebuild: bool = False,
        scanned: bool = False,
    ) -> SyncOutcome:
        """Index the attachment version and make it its attachment's current version, as `make_current` does
        for a page version: the attachment's passages are replaced, its pointer moved and the version
        marked as having been current in one transaction, with `finish(session)`.

        A version older than one that became current meanwhile is `superseded`, in an archived hub
        nothing is written, a `rebuild` makes the passages of a current version again, text `scanned`
        and flagged is `held`, and in a hub without its embedding model it waits, as with `make_current`.
        """
        return await _outcome(
            "attachment version",
            version_id,
            self._make_attachment_current(version_id, skip_archived=not rebuild, scanned=self._scans(scanned), finish=finish),
        )

    def _scans(self, scanned: bool) -> bool:
        """Whether a version asked to be `scanned` is: never with the content scan off, a setting for tests only."""
        return scanned and not self._for_tests.content_scan_off

    # ----- finding passages -----

    async def search(
        self,
        question: str,
        hub_ids: Iterable[UUID],
        limit: int = PASSAGES_GIVEN,
        *,
        asker: UUID | None = None,
        chat_session: UUID | None = None,
    ) -> Found:
        """The `limit` best passages within `hub_ids` by meaning and by words together, best first.

        The hubs must share one embedding model, which turns the question into searchable form; given hubs of more
        than one, it raises ValueError. Both searches get `question` as it is; the `CANDIDATES` best of each are
        joined by place (`_ranking.joined_by_place`). The two read one snapshot of the index, so both see the same
        current versions, pages and hubs. Each passage tells its place in each list, and the result tells what the
        two lists held before the joining and the closeness limit of the hubs' embedding model (`Found`). The caller decides which hubs the asker
        may read. Returns nothing for an empty hub set, asking no model.
        Unlike sync, a provider error (as `QuestionNotEmbedded`) or a database error here is raised, so nothing is
        ever given from word search alone: the caller must be able to tell
        "nothing relevant" from "could not look".

        `asker` is who asks and `chat_session` the asker's chat session the question is asked in, both told to the
        database (`course_work.database.act_for`, `asking_in`): under the API's account its rules admit only the
        current passages of that chat session's hub, and only while the asker is a member of it, whatever `hub_ids`
        says (SR-04). Under it, a search that names nobody or no chat session finds nothing.

        Two settings for tests only change it: without the hub filter, the queries name no hub, `hub_ids` choosing the
        embedding model alone; by meaning only, no word search is made and the passages are the nearest by meaning.
        """
        hub_ids = list(hub_ids)
        query = await self._query(question, hub_ids)
        if query is None:
            return Found([], nearest=None, by_words=False)
        async with self._sessions() as session:
            if asker is not None:
                await act_for(session, asker)
            if chat_session is not None:
                await asking_in(session, chat_session)
            # One snapshot for both searches: under the default READ COMMITTED each statement would see what was
            # committed before it, and a version made current or a page deleted between them would mix two moments.
            await session.connection(
                execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}
            )
            in_hubs = None if self._for_tests.without_hub_filter else hub_ids
            by_meaning = await nearest_passages(
                session, in_hubs, query.vector, query.dimension, query.model, CANDIDATES
            )
            by_words = (
                []
                if self._for_tests.meaning_only
                else await passages_holding_words(
                    session, in_hubs, words(question), query.dimension, query.model, CANDIDATES
                )
            )
        return Found(
            joined_by_place(by_meaning, by_words, limit),
            nearest=by_meaning[0].distance if by_meaning else None,
            by_words=bool(by_words),
            closeness_limit=query.closeness_limit,
            embedded_at=query.location,
        )

    async def meaning_search(self, question: str, hub_ids: Iterable[UUID], limit: int) -> list[Passage]:
        """The `limit` passages nearest in meaning to `question` within `hub_ids`, nearest first.

        Returns nothing for an empty hub set, asking no model; a provider or
        database error is raised.
        """
        hub_ids = list(hub_ids)
        query = await self._query(question, hub_ids)
        if query is None:
            return []
        async with self._sessions() as session:
            return await nearest_passages(session, hub_ids, query.vector, query.dimension, query.model, limit)

    async def word_search(self, question: str, hub_ids: Iterable[UUID], limit: int) -> list[Passage]:
        """Up to `limit` passages within `hub_ids` that hold at least one word of `question`, best first.

        A word few passages of its hub hold counts for more than one many hold
        (`_ranking.passages_holding_words`).

        Words are made by the same rule that made the passages' words when they
        were indexed (`words`). Only the text of passages is looked at, never a
        page's title or a file's name. It covers the same passages as the search
        by meaning, those of the hubs' embedding model, and the question is embedded
        to learn their dimensions. The passages carry no distance.
        """
        hub_ids, question_words = list(hub_ids), words(question)
        query = await self._query(question, hub_ids) if question_words else None
        if query is None:
            return []
        async with self._sessions() as session:
            return await passages_holding_words(session, hub_ids, question_words, query.dimension, query.model, limit)

    async def _query(self, question: str, hub_ids: list[UUID]) -> _Query | None:
        """The question's vector by the hubs' embedding model, its real length and the model's provider and name; None
        for an empty hub set. Raises ValueError, asking no model, when the hubs have more than one embedding model (docs/adr/0014)."""
        if not hub_ids:
            return None
        given = [await self._model_giver.model(hub_id, Use.embedding) for hub_id in hub_ids]
        if len({(g.provider, g.name) for g in given}) > 1:
            raise ValueError("a search is given hubs of one embedding model only")
        try:
            raw_vector = await given[0].model.aembed_query(question)
        except Exception as exc:
            raise QuestionNotEmbedded(f"embedding provider failed ({type(exc).__name__})", given[0].location) from None
        # Stored vectors are padded to one width and remember their real length,
        # so the query is padded the same way and matched on its real length.
        return _Query(
            pad_vector(raw_vector),
            len(raw_vector),
            Choice(given[0].provider, given[0].name),
            given[0].closeness_limit,
            given[0].location,
        )

    # ----- implementation -----

    # `_make_current` and `_make_attachment_current` raise `_SyncFailed`, which
    # `_outcome` turns into a `failed` outcome. With `skip_archived` they write
    # nothing in an archived hub; the hub is asked about again just before
    # writing, since it may be archived while the text is extracted and embedded.

    async def _make_current(
        self,
        version_id: UUID,
        *,
        skip_archived: bool,
        scanned: bool,
        finish: Callable[[AsyncSession], Awaitable[Any]] | None,
    ) -> SyncOutcome:
        async with self._sessions() as session:
            version = await session.get(PageVersion, version_id)
            page = await session.get(Page, version.page_id) if version else None
            if version is None or page is None:
                return SyncOutcome("removed")
            if skip_archived and await _hub_is_archived(session, page.hub_id):
                return SyncOutcome("archived")
            page_id, hub_id, number, content = page.id, page.hub_id, version.version_number, version.content
            its_versions = select(PageVersion.id).where(PageVersion.page_id == page_id)
            of_it = IndexingWork.page_version_id.in_(its_versions)
            approved = await _approved(session, of_it) if scanned else []

        of_page = (PageChunk.page_id == page_id, PageChunk.source_type == ChunkSourceType.page)
        texts = await self._extract(UNREADABLE_PAGE, self._extractor.html, content)
        await self._require_embedding_model(hub_id, texts)
        if scanned and (fragments := await self._scan(hub_id, texts, of_page, approved)):
            return SyncOutcome("held", fragments=fragments)
        vectors, dimension, made_by = await self._embed(hub_id, texts)

        async with self._sessions() as session:
            # Locked until the passages are committed, as a save locks it: two versions of one page are
            # made current one after the other, and the later sees whether the earlier became current.
            page = await session.get(Page, page_id, with_for_update=True)
            if page is None:
                return SyncOutcome("removed")
            newer_has_been_current = await session.scalar(
                select(PageVersion.id)
                .where(
                    PageVersion.page_id == page_id,
                    PageVersion.version_number > number,
                    PageVersion.has_been_current.is_(True),
                )
                .limit(1)
            )
            if newer_has_been_current is not None:
                return SyncOutcome("superseded")
            if skip_archived and await _hub_is_archived(session, hub_id):
                return SyncOutcome("archived")
            # Moving the pointer is not a change of the page: it keeps its place among the recently changed.
            await session.execute(
                update(Page)
                .where(Page.id == page_id)
                .values(current_version_id=version_id, updated_at=Page.updated_at)
            )
            await session.execute(
                update(PageVersion).where(PageVersion.id == version_id).values(has_been_current=True)
            )
            if finish is not None:
                await finish(session)
            return await self._replace(
                session,
                of_page,
                [
                    PageChunk(
                        page_id=page_id,
                        hub_id=hub_id,
                        chunk_index=position,
                        content=passage_text,
                        words=words(passage_text),
                        source_type=ChunkSourceType.page,
                        page_version_id=version_id,
                        embedding=vector,
                        dimension=dimension,
                        embedding_model=made_by and made_by.name,
                        embedding_provider=made_by and made_by.provider,
                    )
                    for position, (passage_text, vector) in enumerate(zip(texts, vectors))
                ],
            )

    async def _make_attachment_current(
        self,
        version_id: UUID,
        *,
        skip_archived: bool,
        scanned: bool,
        finish: Callable[[AsyncSession], Awaitable[Any]] | None,
    ) -> SyncOutcome:
        async with self._sessions() as session:
            version = await session.get(AttachmentVersion, version_id)
            attachment = await session.get(Attachment, version.attachment_id) if version else None
            page = await session.get(Page, attachment.page_id) if attachment else None
            if version is None or attachment is None or page is None:
                return SyncOutcome("removed")
            if skip_archived and await _hub_is_archived(session, page.hub_id):
                return SyncOutcome("archived")
            attachment_id, page_id, hub_id, number = attachment.id, page.id, page.hub_id, version.version_number
            path, content_type, filename = version.storage_path, version.content_type, attachment.filename
            its_versions = select(AttachmentVersion.id).where(AttachmentVersion.attachment_id == attachment_id)
            of_it = IndexingWork.attachment_version_id.in_(its_versions)
            approved = await _approved(session, of_it) if scanned else []

        of_attachment = PageChunk.attachment_id == attachment_id
        # A type that is not searchable (the table of attachment types says which) gives no passages.
        texts = await self._read_file(path, content_type, filename) if is_searchable(content_type) else []
        await self._require_embedding_model(hub_id, texts)
        if scanned and (fragments := await self._scan(hub_id, texts, (of_attachment,), approved)):
            return SyncOutcome("held", fragments=fragments)
        vectors, dimension, made_by = await self._embed(hub_id, texts)

        async with self._sessions() as session:
            # Locked until the passages are committed, as an upload locks it: two versions of one attachment
            # are made current one after the other, and the later sees whether the earlier became current.
            attachment = await session.get(Attachment, attachment_id, with_for_update=True)
            if attachment is None:
                return SyncOutcome("removed")
            newer_has_been_current = await session.scalar(
                select(AttachmentVersion.id)
                .where(
                    AttachmentVersion.attachment_id == attachment_id,
                    AttachmentVersion.version_number > number,
                    AttachmentVersion.has_been_current.is_(True),
                )
                .limit(1)
            )
            if newer_has_been_current is not None:
                return SyncOutcome("superseded")
            if skip_archived and await _hub_is_archived(session, hub_id):
                return SyncOutcome("archived")
            # Moving the pointer is not a change of the attachment.
            await session.execute(
                update(Attachment)
                .where(Attachment.id == attachment_id)
                .values(current_version_id=version_id, updated_at=Attachment.updated_at)
            )
            await session.execute(
                update(AttachmentVersion).where(AttachmentVersion.id == version_id).values(has_been_current=True)
            )
            if finish is not None:
                await finish(session)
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
                        embedding_model=made_by and made_by.name,
                        embedding_provider=made_by and made_by.provider,
                    )
                    for position, (passage_text, vector) in enumerate(zip(texts, vectors))
                ],
            )

    async def _read_file(self, path: str, content_type: str, filename: str) -> list[str]:
        try:
            data = await self._storage.download_file(path)
        except Exception as exc:
            raise _SyncFailed(f"download failed ({type(exc).__name__})") from exc
        texts = await self._extract(UNREADABLE_FILE, self._extractor.file, data, content_type, filename)
        if not texts:
            # A file of a searchable type that holds no text cannot be indexed, as a damaged one cannot.
            raise _SyncFailed(NO_TEXT_IN_FILE, permanent=True)
        return texts

    async def _extract(self, unreadable: str, extract: Callable[..., list[str]], *args: Any) -> list[str]:
        """The passage texts `extract` gives; a permanent failure, with the reason `unreadable`, when it cannot read
        them."""
        # Docling is synchronous and slow to warm up; run it off the event loop
        # so other requests are served meanwhile.
        try:
            return await asyncio.to_thread(extract, *args)
        except ExtractionError as exc:
            # What Docling said is logged with the failure; the editor is told what they can do.
            raise _SyncFailed(unreadable, permanent=True) from exc

    async def _scan(
        self, hub_id: UUID, texts: list[str], current: tuple, approved: list[str]
    ) -> tuple[Fragment, ...]:
        """What the content scan, its patterns and the hub's answering model, finds in those of `texts` that are not
        among the passages in `current`, the current version's, other than the `approved` fragments; a transient
        failure while its model is not given, cannot be reached or answers outside its structure, approved fragments
        or not.

        The passages are sent in batches of `SCAN_BATCH`, the module that gives a model asked before each, as for
        embedding: a batch that returns once its model is no longer permitted is discarded, a transient failure."""
        async with self._sessions() as session:
            known = set(await session.scalars(select(PageChunk.content).where(*current)))
        new = [text for text in dict.fromkeys(texts) if text not in known]
        if not new:
            return ()
        by_model: list[Fragment] = []
        for start in range(0, len(new), SCAN_BATCH):
            try:
                given = await self._model_giver.model(hub_id, Use.answering)
                found = await ask_the_model(given.model, new[start : start + SCAN_BATCH])
            except Exception as exc:
                # The type only, and no chain: a provider's message may quote what it was sent, its key included.
                raise _SyncFailed(f"content scan model failed ({type(exc).__name__})") from None
            if not await self._model_giver.still_permits(hub_id, Use.answering, given):
                raise _SyncFailed("content scan model failed (no longer permitted)")
            by_model += found
        return tuple(dict.fromkeys(not_approved(scan(new) + by_model, approved)))

    async def _require_embedding_model(self, hub_id: UUID, texts: list[str]) -> None:
        """`_WithoutEmbeddingModel` when there are `texts` to embed and the hub is without its embedding model, checked
        before the content scan: a version that waits for the model is not scanned on every attempt, the scan's model
        a cloud one perhaps, but once the model is back."""
        if not texts:
            return
        try:
            await self._model_giver.model(hub_id, Use.embedding)
        except ModelRefused:
            raise _WithoutEmbeddingModel(WITHOUT_EMBEDDING_MODEL) from None

    async def _embed(self, hub_id: UUID, texts: list[str]) -> tuple[list[list[float]], int, Choice | None]:
        """Padded vectors for `texts` by the hub's embedding model, their real length and the model's provider and
        name; nothing to embed gives ([], 0, None). A model not given (`_WithoutEmbeddingModel`) or failing is a
        transient failure.

        The texts are sent in batches of `EMBEDDING_BATCH`, the module that gives a model asked before each: a
        provider switched off meanwhile receives no further batch. A batch already sent is not recalled, but once it
        returns its model must still be permitted, or everything embedded is discarded and the hub is without its
        embedding model."""
        if not texts:
            return [], 0, None
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBEDDING_BATCH):
            batch = texts[start : start + EMBEDDING_BATCH]
            try:
                given = await self._model_giver.model(hub_id, Use.embedding)
            except ModelRefused:
                raise _WithoutEmbeddingModel(WITHOUT_EMBEDDING_MODEL) from None
            try:
                embedded = await given.model.aembed_documents(batch)
            except Exception as exc:
                # The type only, and no chain, as for the scan.
                raise _SyncFailed(f"embedding provider failed ({type(exc).__name__})") from None
            if len(embedded) != len(batch):
                raise _SyncFailed(f"embedding provider returned {len(embedded)} vectors for {len(batch)} passages")
            vectors += embedded
        if not await self._model_giver.still_permits(hub_id, Use.embedding, given):
            raise _WithoutEmbeddingModel(WITHOUT_EMBEDDING_MODEL)
        return [pad_vector(vector) for vector in vectors], len(vectors[0]), Choice(given.provider, given.name)

    async def _replace(
        self, session: AsyncSession, scope: tuple, passages: list[PageChunk]
    ) -> SyncOutcome:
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


async def _hub_is_archived(session: AsyncSession, hub_id: UUID) -> bool:
    # Read from the hub's row: the index does not depend on the request-level
    # module `course_work.archived_hubs`, which raises HTTPException (docs/adr/0002).
    hub = await session.get(Hub, hub_id)
    return hub is not None and hub.archived_at is not None


async def _approved(session: AsyncSession, of_versions: ColumnElement[bool]) -> list[str]:
    """The fragments approved for a page or an attachment: those of every version of it, `of_versions` selects their
    work, that a hub administrator approved. An approval is never taken back."""
    found = await session.scalars(select(IndexingWork.fragments).where(IndexingWork.approved.is_(True), of_versions))
    return [f["fragment"] for fragments in found for f in fragments or ()]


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
        return SyncOutcome("failed", reason=failure.reason, permanent=failure.permanent)
