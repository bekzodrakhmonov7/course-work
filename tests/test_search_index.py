"""The search index, tested through its interface: make_current, make_attachment_current,
search, meaning_search and word_search.

The `sessions` fixture is in tests/conftest.py.
"""

import asyncio
import logging
import math
import traceback
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, func, select, update

from course_work.models import Attachment, AttachmentVersion, Deletion, Hub, ModelPolicy, Page, PageChunk, PageVersion
from tests.api import add_first_system_administrator, auth_header, login, run_the_worker, wiki_client
from tests.fakes import (
    FailingEmbedding,
    FakeExtractor,
    FakeProviders,
    FakeScanModel,
    FakeStorageService,
    fake_embedding,
    make_search_index,
)
from tests.hubs import create_hub


# ---------- seeding content directly in the database ----------


async def add_hub(sessions, name: str = "Hub") -> uuid.UUID:
    async with sessions() as session:
        hub = Hub(name=name)
        session.add(hub)
        await session.commit()
        return hub.id


async def add_page(sessions, hub_id: uuid.UUID, content: str, title: str = "Page") -> uuid.UUID:
    """A page with one version, which is current, as the migration leaves a page; no passages are made yet."""
    async with sessions() as session:
        page = Page(hub_id=hub_id, title=title, content=content)
        session.add(page)
        await session.flush()
        version = PageVersion(
            page_id=page.id, version_number=1, title=title, content=content, is_latest=True, has_been_current=True
        )
        session.add(version)
        await session.flush()
        page.current_version_id = version.id
        await session.commit()
        return page.id


async def newest_page_version(sessions, page_id: uuid.UUID) -> uuid.UUID:
    async with sessions() as session:
        return await session.scalar(
            select(PageVersion.id)
            .where(PageVersion.page_id == page_id)
            .order_by(PageVersion.version_number.desc())
            .limit(1)
        )


async def newest_attachment_version(sessions, attachment_id: uuid.UUID) -> uuid.UUID:
    async with sessions() as session:
        return await session.scalar(
            select(AttachmentVersion.id)
            .where(AttachmentVersion.attachment_id == attachment_id)
            .order_by(AttachmentVersion.version_number.desc())
            .limit(1)
        )


async def index_page(index, sessions, page_id: uuid.UUID):
    """Make the page's newest version current, as the worker does; the outcome."""
    return await index.make_current(await newest_page_version(sessions, page_id))


async def index_attachment(index, sessions, attachment_id: uuid.UUID):
    """Make the attachment's newest version current, as the worker does; the outcome."""
    return await index.make_attachment_current(await newest_attachment_version(sessions, attachment_id))


async def add_attachment(
    sessions,
    storage: FakeStorageService,
    page_id: uuid.UUID,
    data: bytes,
    content_type: str = "text/plain",
    filename: str = "notes.txt",
) -> uuid.UUID:
    """An attachment with one version, which is current."""
    attachment_id, version_id = uuid.uuid4(), uuid.uuid4()
    path = f"{page_id}/{version_id}"
    await storage.upload_file(path, data)
    async with sessions() as session:
        session.add(
            Attachment(
                id=attachment_id,
                page_id=page_id,
                filename=filename,
                folded_name=filename.casefold(),
                current_version_id=version_id,
            )
        )
        await session.flush()
        session.add(
            AttachmentVersion(
                id=version_id,
                attachment_id=attachment_id,
                version_number=1,
                content_type=content_type,
                file_size=len(data),
                storage_path=path,
                has_been_current=True,
            )
        )
        await session.commit()
    return attachment_id


async def add_version(
    sessions,
    storage: FakeStorageService,
    attachment_id: uuid.UUID,
    data: bytes,
    content_type: str = "text/plain",
) -> uuid.UUID:
    """A new version of the attachment, uploaded and not current until it is indexed (`make_attachment_current`)."""
    version_id = uuid.uuid4()
    path = f"{attachment_id}/{version_id}"
    await storage.upload_file(path, data)
    async with sessions() as session:
        attachment = await session.get(Attachment, attachment_id)
        session.add(
            AttachmentVersion(
                id=version_id,
                attachment_id=attachment_id,
                version_number=attachment.version_count + 1,
                content_type=content_type,
                file_size=len(data),
                storage_path=path,
            )
        )
        await session.commit()
    return version_id


async def set_page_content(sessions, page_id: uuid.UUID, content: str) -> None:
    """The page is saved: it gains a newest version of `content`, not current until it is indexed (`index_page`)."""
    async with sessions() as session:
        number = await session.scalar(select(func.max(PageVersion.version_number)).where(PageVersion.page_id == page_id))
        await session.execute(update(PageVersion).where(PageVersion.page_id == page_id).values(is_latest=False))
        session.add(
            PageVersion(page_id=page_id, version_number=number + 1, title="Page", content=content, is_latest=True)
        )
        await session.execute(update(Page).where(Page.id == page_id).values(content=content))
        await session.commit()


async def remove_page(sessions, page_id: uuid.UUID) -> None:
    async with sessions() as session:
        await session.execute(delete(Attachment).where(Attachment.page_id == page_id))
        await session.execute(delete(Page).where(Page.id == page_id))
        await session.commit()


async def remove_attachment(sessions, attachment_id: uuid.UUID) -> None:
    async with sessions() as session:
        await session.execute(delete(Attachment).where(Attachment.id == attachment_id))
        await session.commit()


async def indexed_texts(sessions, hub_id: uuid.UUID) -> list[str]:
    """Every passage the index holds for a hub's current versions of pages not deleted, as sorted text; read from the
    database, since no search finds the passages of an archived hub."""
    async with sessions() as session:
        return sorted(
            await session.scalars(
                select(PageChunk.content).where(
                    PageChunk.hub_id == hub_id,
                    PageChunk.page_id.in_(select(Page.id).where(Page.deletion_id.is_(None))),
                    PageChunk.page_version_id.in_(select(Page.current_version_id))
                    | PageChunk.attachment_version_id.in_(select(Attachment.current_version_id)),
                )
            )
        )


# ---------- make_current ----------


async def test_a_page_version_made_current_is_found_by_its_text(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "Quillport is the capital|Bananas are yellow|Tiptap is an editor")

    outcome = await index_page(index, sessions, page_id)

    assert (outcome.status, outcome.passages) == ("indexed", 3)
    found = await index.search("Bananas are yellow", [hub_id], limit=2)
    assert len(found) == 2
    nearest = found[0]
    assert nearest.text == "Bananas are yellow"
    assert nearest.distance == pytest.approx(0.0, abs=1e-6)
    assert nearest.distance <= found[1].distance
    assert (nearest.page_id, nearest.hub_id) == (page_id, hub_id)
    assert (nearest.source_type, nearest.attachment_id) == ("page", None)
    assert nearest.position == 1


async def test_a_new_version_made_current_replaces_the_old_passages(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "first|second")
    await index_page(index, sessions, page_id)

    await set_page_content(sessions, page_id, "only")
    assert await indexed_texts(sessions, hub_id) == ["first", "second"]
    outcome = await index_page(index, sessions, page_id)

    assert (outcome.status, outcome.passages) == ("indexed", 1)
    assert await indexed_texts(sessions, hub_id) == ["only"]


async def test_a_rebuild_makes_the_passages_of_the_current_version_again(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "first|second")
    current_id = await newest_page_version(sessions, page_id)
    await index.make_current(current_id)
    # Saved, and not indexed yet.
    await set_page_content(sessions, page_id, "only")

    outcome = await index.make_current(current_id, rebuild=True)

    assert (outcome.status, outcome.passages) == ("indexed", 2)
    assert await indexed_texts(sessions, hub_id) == ["first", "second"]


async def test_a_page_with_no_text_is_cleared_from_the_index(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "something")
    await index_page(index, sessions, page_id)

    await set_page_content(sessions, page_id, "")
    outcome = await index_page(index, sessions, page_id)

    assert outcome.status == "cleared"
    assert await indexed_texts(sessions, hub_id) == []


async def test_failed_extraction_keeps_the_old_passages(sessions):
    extractor = FakeExtractor()
    index = make_search_index(sessions, extractor=extractor)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "kept one|kept two")
    await index_page(index, sessions, page_id)

    await set_page_content(sessions, page_id, "new text")
    extractor.fail = True
    outcome = await index_page(index, sessions, page_id)

    assert outcome.status == "failed"
    assert outcome.reason
    assert await indexed_texts(sessions, hub_id) == ["kept one", "kept two"]


async def test_a_rate_limited_embedding_provider_keeps_the_old_passages(sessions):
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "kept one|kept two")
    await index_page(make_search_index(sessions), sessions, page_id)

    await set_page_content(sessions, page_id, "new text")
    limited = make_search_index(sessions, embedding=FailingEmbedding(size=16))
    outcome = await index_page(limited, sessions, page_id)

    assert outcome.status == "failed"
    assert outcome.passages == 0
    assert await indexed_texts(sessions, hub_id) == ["kept one", "kept two"]


SECRET = "sk-the-secret-key"


class LeakyEmbedding(FailingEmbedding):
    """A provider whose every error quotes the key it was sent."""

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError(f"401 invalid key {SECRET}")

    async def aembed_query(self, text: str) -> list[float]:
        raise RuntimeError(f"401 invalid key {SECRET}")


class LeakyScanModel(FakeScanModel):
    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        raise RuntimeError(f"401 invalid key {SECRET}")


async def test_a_failing_provider_is_logged_and_raised_by_its_type_never_with_what_it_said(sessions, caplog):
    caplog.set_level(logging.DEBUG)
    hub_id = await add_hub(sessions)
    version_id = await newest_page_version(sessions, await add_page(sessions, hub_id, "some text"))
    embedding_fails = make_search_index(sessions, embedding=LeakyEmbedding(size=16))
    scan_fails = make_search_index(sessions, scan_verdicts=LeakyScanModel())

    embedded = await embedding_fails.make_current(version_id)
    scanned = await scan_fails.make_current(version_id, scanned=True)
    with pytest.raises(Exception) as searched:
        await embedding_fails.search("some text", [hub_id])

    assert (embedded.reason, scanned.reason) == (
        "embedding provider failed (RuntimeError)",
        "content scan model failed (RuntimeError)",
    )
    assert "RuntimeError" in str(searched.value)
    assert SECRET not in caplog.text
    assert SECRET not in "".join(traceback.format_exception(searched.value))


async def test_a_deleted_page_takes_all_its_passages_along_and_its_version_is_not_made_current(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    attachment_id = await add_attachment(sessions, storage, page_id, b"file text")
    other_page_id = await add_page(sessions, hub_id, "survivor")
    await index_page(index, sessions, page_id)
    await index_attachment(index, sessions, attachment_id)
    await index_page(index, sessions, other_page_id)
    version_id = await newest_page_version(sessions, page_id)

    await remove_page(sessions, page_id)
    outcome = await index.make_current(version_id)

    assert outcome.status == "removed"
    assert await indexed_texts(sessions, hub_id) == ["survivor"]


async def test_a_version_older_than_one_made_current_while_it_was_indexed_never_becomes_current(sessions):
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "version one")
    await index_page(make_search_index(sessions), sessions, page_id)
    await set_page_content(sessions, page_id, "version two")

    class SavedAgainWhileEmbedding:
        """Stands in for a slow provider: the page is saved again, and that version made current, before it answers."""

        inner = fake_embedding()

        async def aembed_documents(self, texts):
            await set_page_content(sessions, page_id, "version three")
            await index_page(make_search_index(sessions), sessions, page_id)
            return await self.inner.aembed_documents(texts)

        async def aembed_query(self, query):
            return await self.inner.aembed_query(query)

    slow = make_search_index(sessions, embedding=SavedAgainWhileEmbedding())
    async with sessions() as session:
        version_two = await session.scalar(
            select(PageVersion.id).where(PageVersion.page_id == page_id, PageVersion.version_number == 2)
        )
    outcome = await slow.make_current(version_two)

    assert outcome.status == "superseded"
    assert await indexed_texts(sessions, hub_id) == ["version three"]


async def test_making_a_page_version_current_does_not_touch_its_attachments(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    attachment_id = await add_attachment(sessions, storage, page_id, b"file text")
    await index_attachment(index, sessions, attachment_id)
    downloads_before = storage.downloads

    await set_page_content(sessions, page_id, "page text edited")
    await index_page(index, sessions, page_id)

    assert storage.downloads == downloads_before
    assert await indexed_texts(sessions, hub_id) == ["file text", "page text edited"]


# ---------- make_attachment_current ----------


async def test_an_attachment_version_made_current_is_found_by_its_text(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    await index_page(index, sessions, page_id)
    attachment_id = await add_attachment(sessions, storage, page_id, b"kiwi is green|plum is purple")

    outcome = await index_attachment(index, sessions, attachment_id)

    assert (outcome.status, outcome.passages) == ("indexed", 2)
    nearest = (await index.search("plum is purple", [hub_id]))[0]
    assert nearest.text == "plum is purple"
    assert (nearest.source_type, nearest.attachment_id) == ("attachment", attachment_id)
    assert (nearest.page_id, nearest.hub_id) == (page_id, hub_id)
    assert await indexed_texts(sessions, hub_id) == ["kiwi is green", "page text", "plum is purple"]


async def test_a_passage_of_an_attachment_names_the_attachment_version_it_came_from(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    await index_page(index, sessions, page_id)
    attachment_id = await add_attachment(sessions, storage, page_id, b"kiwi is green")
    async with sessions() as session:
        current_version_id = (await session.get(Attachment, attachment_id)).current_version_id

    await index_attachment(index, sessions, attachment_id)

    from_attachment = (await index.search("kiwi is green", [hub_id]))[0]
    from_page = (await index.search("page text", [hub_id]))[0]
    assert from_attachment.attachment_version_id == current_version_id
    assert from_page.attachment_version_id is None


@pytest.mark.parametrize(
    "content_type, filename",
    [
        ("application/rtf", "letter.rtf"),
        ("image/png", "scan.png"),
    ],
)
async def test_an_attachment_of_a_type_that_is_not_searchable_gives_no_passages_whatever_it_holds(
    sessions, content_type: str, filename: str
):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    await index_page(index, sessions, page_id)
    # Text the extractor would read, were it asked.
    attachment_id = await add_attachment(
        sessions, storage, page_id, b"kiwi is green", content_type=content_type, filename=filename
    )

    outcome = await index_attachment(index, sessions, attachment_id)

    assert (outcome.status, outcome.passages) == ("cleared", 0)
    assert await indexed_texts(sessions, hub_id) == ["page text"]


async def test_a_failed_download_keeps_the_old_passages(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    attachment_id = await add_attachment(sessions, storage, page_id, b"file text")
    await index_attachment(index, sessions, attachment_id)

    storage.fail_downloads = True
    outcome = await index_attachment(index, sessions, attachment_id)

    assert outcome.status == "failed"
    assert await indexed_texts(sessions, hub_id) == ["file text"]


async def test_a_deleted_attachment_takes_only_its_passages_along_and_its_version_is_not_made_current(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    gone_id = await add_attachment(sessions, storage, page_id, b"gone file", filename="gone.txt")
    kept_id = await add_attachment(sessions, storage, page_id, b"kept file", filename="kept.txt")
    await index_page(index, sessions, page_id)
    await index_attachment(index, sessions, gone_id)
    await index_attachment(index, sessions, kept_id)
    version_id = await newest_attachment_version(sessions, gone_id)

    await remove_attachment(sessions, gone_id)
    outcome = await index.make_attachment_current(version_id)

    assert outcome.status == "removed"
    assert await indexed_texts(sessions, hub_id) == ["kept file", "page text"]


# ---------- attachment versions ----------


async def test_once_a_new_version_is_indexed_a_search_finds_passages_of_that_version_only(sessions):
    storage = FakeStorageService()
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    attachment_id = await add_attachment(sessions, storage, page_id, b"tea is green|kiwi is green")
    await index_attachment(make_search_index(sessions, storage=storage), sessions, attachment_id)
    version_id = await add_version(sessions, storage, attachment_id, b"tea is black")
    found_while_reading = []

    class SearchedWhileEmbedding:
        """Stands in for the provider; a search runs while the new version's passages are being made."""

        inner = fake_embedding()

        async def aembed_documents(self, texts):
            found = await make_search_index(sessions).meaning_search("anything", [hub_id], limit=50)
            found_while_reading.extend(sorted(p.text for p in found))
            return await self.inner.aembed_documents(texts)

        async def aembed_query(self, query):
            return await self.inner.aembed_query(query)

    index = make_search_index(sessions, storage=storage, embedding=SearchedWhileEmbedding())
    outcome = await index.make_attachment_current(version_id)

    assert (outcome.status, outcome.passages) == ("indexed", 1)
    # Until the swap the earlier version answers, after it the new one alone: never both.
    assert found_while_reading == ["kiwi is green", "tea is green"]
    assert await indexed_texts(sessions, hub_id) == ["tea is black"]


async def test_if_reading_a_new_version_fails_the_passages_of_the_previous_version_stay(sessions):
    storage = FakeStorageService()
    extractor = FakeExtractor()
    index = make_search_index(sessions, storage=storage, extractor=extractor)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    attachment_id = await add_attachment(sessions, storage, page_id, b"tea is green")
    await index_attachment(index, sessions, attachment_id)
    version_id = await add_version(sessions, storage, attachment_id, b"tea is black")

    extractor.fail = True
    outcome = await index.make_attachment_current(version_id)

    assert outcome.status == "failed"
    assert await indexed_texts(sessions, hub_id) == ["tea is green"]


async def test_a_new_version_of_a_type_that_is_not_searchable_leaves_no_passages_of_the_earlier_versions(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    attachment_id = await add_attachment(sessions, storage, page_id, b"tea is green")
    await index_attachment(index, sessions, attachment_id)
    version_id = await add_version(
        sessions, storage, attachment_id, b"{\\rtf1 tea is black}", content_type="application/rtf"
    )

    outcome = await index.make_attachment_current(version_id)

    assert outcome.status == "cleared"
    assert await indexed_texts(sessions, hub_id) == []


async def test_a_version_indexed_after_a_newer_version_became_current_writes_nothing(sessions):
    storage = FakeStorageService()
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    attachment_id = await add_attachment(sessions, storage, page_id, b"tea is green")
    await index_attachment(make_search_index(sessions, storage=storage), sessions, attachment_id)
    second_id = await add_version(sessions, storage, attachment_id, b"tea is black")

    class VersionMadeCurrentWhileEmbedding:
        """Stands in for a slow provider: a third version is uploaded and made current before it answers."""

        inner = fake_embedding()

        async def aembed_documents(self, texts):
            third_id = await add_version(sessions, storage, attachment_id, b"tea is white")
            await make_search_index(sessions, storage=storage).make_attachment_current(third_id)
            return await self.inner.aembed_documents(texts)

        async def aembed_query(self, query):
            return await self.inner.aembed_query(query)

    slow = make_search_index(sessions, storage=storage, embedding=VersionMadeCurrentWhileEmbedding())
    outcome = await slow.make_attachment_current(second_id)

    # The second version must not put itself back over the third.
    assert outcome.status == "superseded"
    assert await indexed_texts(sessions, hub_id) == ["tea is white"]


async def test_a_version_made_current_while_another_writes_its_passages_supersedes_the_other(sessions):
    storage = FakeStorageService()
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    attachment_id = await add_attachment(sessions, storage, page_id, b"tea is green")
    index = make_search_index(sessions, storage=storage)
    await index_attachment(index, sessions, attachment_id)
    second_id = await add_version(sessions, storage, attachment_id, b"tea is black")

    # A third version is being made current: the attachment is locked and the pointer moved, not yet committed.
    async with sessions() as upload:
        third = AttachmentVersion(
            attachment_id=attachment_id,
            version_number=3,
            content_type="text/plain",
            file_size=12,
            storage_path="x",
            has_been_current=True,
        )
        upload.add(third)
        await upload.flush()
        await upload.execute(update(Attachment).where(Attachment.id == attachment_id).values(current_version_id=third.id))
        second = asyncio.create_task(index.make_attachment_current(second_id))
        await asyncio.wait({second}, timeout=1)
        await upload.commit()
    outcome = await second

    # The second waits for it and writes nothing: the passages are the third version's own indexing's to write,
    # and those of the first, no longer current, answer no question.
    assert outcome.status == "superseded"
    assert await indexed_texts(sessions, hub_id) == []


# ---------- search ----------


async def test_search_stays_inside_the_hubs_it_is_given(sessions):
    index = make_search_index(sessions)
    open_hub = await add_hub(sessions, "Open")
    private_hub = await add_hub(sessions, "Private")
    await index_page(index, sessions, await add_page(sessions, open_hub, "open text"))
    await index_page(index, sessions, await add_page(sessions, private_hub, "secret text"))

    assert [p.text for p in await index.search("secret text", [open_hub])] == ["open text"]
    assert [p.text for p in await index.search("secret text", [private_hub])] == ["secret text"]
    both = await index.search("secret text", [open_hub, private_hub])
    assert [p.text for p in both] == ["secret text", "open text"]


async def test_search_in_no_hubs_finds_nothing_and_does_not_call_the_provider(sessions):
    class MustNotBeCalled:
        async def aembed_query(self, query):
            raise AssertionError("the embedding provider was called for an empty hub set")

    index = make_search_index(sessions, embedding=MustNotBeCalled())

    assert await index.search("anything", []) == []
    assert await index.meaning_search("anything", [], 8) == []
    assert await index.word_search("anything", [], 8) == []


async def test_search_by_meaning_returns_at_most_the_requested_number_nearest_first(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "one|two|three|four"))

    found = await index.meaning_search("three", [hub_id], limit=3)

    assert len(found) == 3
    assert found[0].text == "three"
    assert [p.distance for p in found] == sorted(p.distance for p in found)


async def test_passages_from_another_embedding_model_are_not_candidates(sessions):
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "old model passage")
    await index_page(make_search_index(sessions, embedding=fake_embedding(size=32)), sessions, page_id)

    other_model = make_search_index(sessions, embedding=fake_embedding(size=16))
    same_model = make_search_index(sessions, embedding=fake_embedding(size=32))

    assert await other_model.search("old model passage", [hub_id]) == []
    assert [p.text for p in await same_model.search("old model passage", [hub_id])] == ["old model passage"]


async def test_passages_from_another_embedding_model_are_not_found_by_words_nor_make_a_word_common(sessions):
    hub_id = await add_hub(sessions)
    other_model_page = await add_page(sessions, hub_id, "budget a|budget b|budget c|budget d|budget e")
    await index_page(make_search_index(sessions, embedding=fake_embedding(size=32)), sessions, other_model_page)
    index = make_search_index(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "invoice memo|invoice note|budget plan|invoice plan"))

    ranked = [p.text for p in await index.word_search("invoice budget", [hub_id], limit=50)]

    assert ranked[0] == "budget plan"
    assert sorted(ranked) == ["budget plan", "invoice memo", "invoice note", "invoice plan"]


async def _left_by_another_model(sessions) -> None:
    """As if every passage stored so far had been made by another model of the on-premises provider, of the same
    dimensions."""
    async with sessions() as session:
        await session.execute(update(PageChunk).values(embedding_model="another-model"))
        await session.commit()


async def test_a_hub_holding_passages_of_two_models_of_the_same_dimensions_finds_only_its_embedding_models(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "oolong"))
    await _left_by_another_model(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "oolong tea"))

    assert [p.text for p in await index.search("oolong", [hub_id])] == ["oolong tea"]
    assert [p.text for p in await index.word_search("oolong", [hub_id], limit=50)] == ["oolong tea"]


async def test_passages_of_another_providers_model_of_the_same_name_are_found_by_no_search(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "oolong"))
    async with sessions() as session:
        # As if the cloud provider had a model of the on-premises default's name and had made them.
        await session.execute(update(PageChunk).values(embedding_provider="cloud"))
        await session.commit()

    assert await index.search("oolong", [hub_id]) == []
    assert await index.word_search("oolong", [hub_id], limit=50) == []


async def test_the_rarity_of_a_word_is_counted_over_passages_of_the_hubs_embedding_model_only(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    # Counted with these, "tea" would be held by 26 of 27 passages, common, and find nothing.
    await index_page(index, sessions, await add_page(sessions, hub_id, "|".join(f"tea {i}" for i in range(25))))
    await _left_by_another_model(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "tea|coffee"))

    assert [p.text for p in await index.word_search("tea", [hub_id], limit=50)] == ["tea"]


async def hubs_of_two_embedding_models(sessions):
    """A search index, a hub of the on-premises embedding model and one of the cloud one, both of 16 dimensions, each
    holding "oolong"; and the fake registry."""
    providers = FakeProviders(sessions)
    local_hub, cloud_hub = await add_hub(sessions, "Local"), await add_hub(sessions, "Cloud")
    async with sessions() as session:
        await session.execute(
            update(Hub)
            .where(Hub.id == cloud_hub)
            .values(
                model_policy=ModelPolicy.any_configured_provider,
                embedding_provider="cloud",
                embedding_model="cloud-embedding",
            )
        )
        await session.commit()
    index = make_search_index(sessions, providers=providers)
    for hub_id in (local_hub, cloud_hub):
        await index_page(index, sessions, await add_page(sessions, hub_id, "oolong"))
    providers.local.embedding.received.clear()
    providers.cloud.embedding.received.clear()
    return index, local_hub, cloud_hub, providers


async def test_two_hubs_whose_embedding_models_have_the_same_dimensions_each_find_only_their_own_passages(sessions):
    index, local_hub, cloud_hub, providers = await hubs_of_two_embedding_models(sessions)

    for hub_id, embedding in ((local_hub, providers.local.embedding), (cloud_hub, providers.cloud.embedding)):
        assert {p.hub_id for p in await index.search("oolong", [hub_id])} == {hub_id}
        assert {p.hub_id for p in await index.word_search("oolong", [hub_id], limit=50)} == {hub_id}
        assert embedding.received == ["oolong", "oolong"]


async def test_a_search_given_hubs_of_two_embedding_models_raises_and_sends_the_question_nowhere(sessions):
    index, local_hub, cloud_hub, providers = await hubs_of_two_embedding_models(sessions)

    for search in (index.search, index.meaning_search, index.word_search):
        with pytest.raises(ValueError):
            await search("oolong", [local_hub, cloud_hub], 8)
    assert providers.local.received + providers.cloud.received == []


# ---------- word search ----------


async def found_by_words(index, question: str, hub_ids) -> list[str]:
    return sorted(p.text for p in await index.word_search(question, hub_ids, limit=50))


async def test_a_code_is_found_by_any_of_its_words_in_any_case_and_with_any_separator(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "Invoice INV-2024/07 is paid|Bananas are yellow"))

    for question in ("inv 2024", "INV/2024", "07"):
        assert await found_by_words(index, question, [hub_id]) == ["Invoice INV-2024/07 is paid"], question


async def test_the_marks_on_latin_letters_are_ignored_both_ways(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "Įmonė pateikia|Imone pays"))

    for question in ("imone", "ĮMONĖ", "įmonė"):
        assert await found_by_words(index, question, [hub_id]) == ["Imone pays", "Įmonė pateikia"], question


async def test_cyrillic_letters_are_kept_as_they_are(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "мой отчёт|мои отчет"))

    assert await found_by_words(index, "МОЙ", [hub_id]) == ["мой отчёт"]
    assert await found_by_words(index, "мои", [hub_id]) == ["мои отчет"]
    assert await found_by_words(index, "отчёт", [hub_id]) == ["мой отчёт"]
    assert await found_by_words(index, "отчет", [hub_id]) == ["мои отчет"]


async def test_another_form_of_a_word_is_another_word(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "All contracts are signed"))

    assert await found_by_words(index, "contract", [hub_id]) == []


async def test_a_passage_holding_one_word_of_the_question_is_found(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "The warehouse opens at nine|Bananas are yellow"))

    found = await found_by_words(index, "where is our spare warehouse key", [hub_id])

    assert found == ["The warehouse opens at nine"]


async def test_a_word_only_in_the_page_title_or_the_file_name_finds_nothing(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text", title="Quillport handbook")
    await index_page(index, sessions, page_id)
    await index_attachment(index, sessions, await add_attachment(sessions, storage, page_id, b"file text", filename="zephyr.txt"))

    assert await found_by_words(index, "quillport", [hub_id]) == []
    assert await found_by_words(index, "zephyr", [hub_id]) == []
    assert await found_by_words(index, "text", [hub_id]) == ["file text", "page text"]


async def test_word_search_stays_inside_the_hubs_it_is_given_and_skips_deleted_pages(sessions):
    index = make_search_index(sessions)
    open_hub = await add_hub(sessions, "Open")
    private_hub = await add_hub(sessions, "Private")
    await index_page(index, sessions, await add_page(sessions, open_hub, "open report"))
    await index_page(index, sessions, await add_page(sessions, private_hub, "secret report"))
    deleted_id = await add_page(sessions, open_hub, "deleted report")
    await index_page(index, sessions, deleted_id)
    await set_pages_deleted(sessions, open_hub, [deleted_id], deleted=True)

    assert await found_by_words(index, "report", [open_hub]) == ["open report"]
    assert await found_by_words(index, "report", [open_hub, private_hub]) == ["open report", "secret report"]
    assert await found_by_words(index, "report", []) == []


async def test_saving_a_page_again_or_a_new_attachment_version_replaces_their_words(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "old page words")
    attachment_id = await add_attachment(sessions, storage, page_id, b"old file words")
    await index_page(index, sessions, page_id)
    await index_attachment(index, sessions, attachment_id)

    await set_page_content(sessions, page_id, "new page text")
    await index_page(index, sessions, page_id)
    assert await found_by_words(index, "old", [hub_id]) == ["old file words"]

    await add_version(sessions, storage, attachment_id, b"new file text")
    await index_attachment(index, sessions, attachment_id)
    assert await found_by_words(index, "old words", [hub_id]) == []
    assert await found_by_words(index, "new", [hub_id]) == ["new file text", "new page text"]


async def test_a_question_with_no_letter_and_no_digit_finds_nothing(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "a - b / c ?"))

    assert await found_by_words(index, " -/?!… ", [hub_id]) == []


async def test_word_search_reads_passages_of_current_versions_only_as_the_search_by_meaning_does(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "oolong report")
    attachment_id = await add_attachment(sessions, storage, page_id, b"assam report")
    await index_page(index, sessions, page_id)
    await index_attachment(index, sessions, attachment_id)
    first_page_version = await newest_page_version(sessions, page_id)
    first_attachment_version = await newest_attachment_version(sessions, attachment_id)
    await set_page_content(sessions, page_id, "sencha report")
    await add_version(sessions, storage, attachment_id, b"matcha report")
    await index_page(index, sessions, page_id)
    await index_attachment(index, sessions, attachment_id)

    # The pointers go back while the passages of the newer versions stay: those passages are of no current version.
    async with sessions() as session:
        await session.execute(update(Page).where(Page.id == page_id).values(current_version_id=first_page_version))
        await session.execute(
            update(Attachment)
            .where(Attachment.id == attachment_id)
            .values(current_version_id=first_attachment_version)
        )
        await session.commit()

    assert await found_by_words(index, "sencha matcha report", [hub_id]) == []
    assert await index.meaning_search("sencha report", [hub_id], limit=50) == []
    assert await index.search("sencha matcha report", [hub_id]) == []


# ---------- word search: a rare word counts for more than a common one ----------


async def ranked_by_words(index, question: str, hub_ids, limit: int = 50) -> list[str]:
    return [p.text for p in await index.word_search(question, hub_ids, limit=limit)]


async def set_pages_deleted(sessions, hub_id: uuid.UUID, page_ids, deleted: bool) -> None:
    """Pages put into one deletion of the hub, or taken out of it again (restored)."""
    async with sessions() as session:
        deletion_id = None
        if deleted:
            now = datetime(2026, 11, 19, tzinfo=timezone.utc)
            deletion = Deletion(hub_id=hub_id, deleted_at=now, by_hub_administrator=True, restorable_until=now)
            session.add(deletion)
            await session.flush()
            deletion_id = deletion.id
        await session.execute(update(Page).where(Page.id.in_(page_ids)).values(deletion_id=deletion_id))
        await session.commit()


async def test_a_rare_code_stands_above_passages_sharing_only_a_common_word(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(
        index, sessions, await add_page(sessions, hub_id, "the cat sat|the dog ran|the bird flew|the QX-17 manual|the end")
    )

    ranked = await ranked_by_words(index, "what is the QX-17", [hub_id])

    assert ranked[0] == "the QX-17 manual"
    assert len(ranked) == 5


async def test_two_rare_words_stand_above_five_common_ones(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    common = "|".join(f"alpha beta gamma delta epsilon note{i}" for i in range(8))
    await index_page(index, sessions, await add_page(sessions, hub_id, f"{common}|zeta eta"))

    ranked = await ranked_by_words(index, "alpha beta gamma delta epsilon zeta eta", [hub_id])

    assert ranked[0] == "zeta eta"


async def test_each_hub_counts_rarity_over_its_own_passages(sessions):
    index = make_search_index(sessions)
    hub_a = await add_hub(sessions, "A")
    hub_b = await add_hub(sessions, "B")
    await index_page(index, sessions, await add_page(sessions, hub_a, "invoice one|invoice two|invoice three|budget plan"))
    await index_page(index, sessions, await add_page(sessions, hub_b, "budget one|budget two|budget three|invoice plan"))

    assert (await ranked_by_words(index, "invoice budget", [hub_a]))[0] == "budget plan"
    assert (await ranked_by_words(index, "invoice budget", [hub_b]))[0] == "invoice plan"
    both = await ranked_by_words(index, "invoice budget", [hub_a, hub_b])
    assert set(both[:2]) == {"budget plan", "invoice plan"}


async def test_deleting_the_pages_that_made_a_word_common_makes_it_rare_and_restoring_undoes_it(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "invoice plan|invoice memo|invoice note"))
    await index_page(index, sessions, await add_page(sessions, hub_id, "budget plan"))
    common_maker = await add_page(sessions, hub_id, "budget one|budget two|budget three|budget four")
    await index_page(index, sessions, common_maker)

    def budget_above_invoice(ranked):
        return ranked.index("budget plan") < ranked.index("invoice plan")

    assert not budget_above_invoice(await ranked_by_words(index, "invoice budget", [hub_id]))

    await set_pages_deleted(sessions, hub_id, [common_maker], deleted=True)
    assert budget_above_invoice(await ranked_by_words(index, "invoice budget", [hub_id]))

    await set_pages_deleted(sessions, hub_id, [common_maker], deleted=False)
    assert not budget_above_invoice(await ranked_by_words(index, "invoice budget", [hub_id]))


async def test_passages_of_equal_weight_come_back_in_the_same_order_every_time(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    for i in range(4):
        await index_page(index, sessions, await add_page(sessions, hub_id, f"report {i}a|report {i}b"))

    ranked = [(p.page_id, p.position) for p in await index.word_search("report", [hub_id], limit=50)]

    # By page, then by position: the pages' ids are random, so the order of writing does not give this one.
    assert len(ranked) == 8
    assert ranked == sorted(ranked)


async def test_word_search_returns_no_more_passages_than_the_limit(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "report a|report b|report c|report QX-17"))

    assert await ranked_by_words(index, "report QX-17", [hub_id], limit=2) == ["report QX-17", "report a"]
    assert await ranked_by_words(index, "report", [hub_id], limit=0) == []


async def test_a_word_most_of_a_large_hub_holds_finds_nothing_by_itself(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    common = [f"at desk {i}" for i in range(21)]
    await index_page(index, sessions, await add_page(sessions, hub_id, "|".join(common + ["QX-17 at night"] + notes(60))))

    # 22 of 82 passages hold "at": more than 20 and more than a fifth of the hub.
    assert await ranked_by_words(index, "at", [hub_id]) == []
    assert await ranked_by_words(index, "where at night", [hub_id]) == ["QX-17 at night"]


async def test_a_word_a_fifth_of_the_hub_or_twenty_passages_hold_still_finds_them(sessions):
    index = make_search_index(sessions)
    small = await add_hub(sessions, "small")
    await index_page(index, sessions, await add_page(sessions, small, "|".join(f"at desk {i}" for i in range(20))))
    large = await add_hub(sessions, "large")
    await index_page(index, sessions, await add_page(sessions, large, "|".join([f"at desk {i}" for i in range(21)] + notes(84))))

    assert len(await ranked_by_words(index, "at", [small])) == 20  # every passage of the hub, but only 20
    assert len(await ranked_by_words(index, "at", [large])) == 21  # 21 of 105 is a fifth, not more


# ---------- search: both searches joined by place ----------


class NearestInOrder:
    """An embedding model by which every question is nearest to `order[0]`, then to `order[1]`, and so on.

    A text not in `order` is the farthest of all.
    """

    def __init__(self, order: list[str]):
        self.place = {text: i for i, text in enumerate(order)}

    async def aembed_query(self, query):
        return [1.0, 0.0]

    async def aembed_documents(self, texts):
        def vector(text):
            if text not in self.place:
                return [-1.0, 0.0]
            angle = math.radians(0.5 * (self.place[text] + 1))
            return [math.cos(angle), math.sin(angle)]

        return [vector(text) for text in texts]


async def hub_in_meaning_order(sessions, texts: list[str], page: list[str] | None = None):
    """A hub with one page whose passages are `texts`, nearest in meaning to any question in that order.

    The page holds them in the order of `page`, `texts` when not given.
    """
    index = make_search_index(sessions, embedding=NearestInOrder(texts))
    hub_id = await add_hub(sessions)
    await index_page(index, sessions, await add_page(sessions, hub_id, "|".join(page or texts)))
    return index, hub_id


async def test_a_passage_thirtieth_by_meaning_and_first_by_words_is_given(sessions):
    texts = [f"note {i}" for i in range(29)] + ["the QX17 manual"]
    index, hub_id = await hub_in_meaning_order(sessions, texts)

    given = [p.text for p in await index.search("where is QX17", [hub_id])]

    assert len(given) == 8
    assert "the QX17 manual" in given


def notes(count: int) -> list[str]:
    return [f"note n{i}" for i in range(1, count + 1)]


def reports(count: int) -> list[str]:
    """Passages holding the word "report": asked "report", word search ranks them in this order."""
    return [f"report r{i}" for i in range(1, count + 1)]


async def test_two_middle_places_stand_above_one_better_place_in_a_single_list(sessions):
    by_meaning = notes(11) + ["report r9"] + [r for r in reports(20) if r != "report r9"]
    index, hub_id = await hub_in_meaning_order(sessions, by_meaning, page=notes(11) + reports(20))

    joined = {p.text: p for p in await index.search("report", [hub_id], limit=40)}
    order = list(joined)

    assert (joined["report r9"].meaning_place, joined["report r9"].word_place) == (12, 9)
    assert (joined["note n10"].meaning_place, joined["note n10"].word_place) == (10, None)
    assert order.index("report r9") < order.index("note n10")


async def test_every_passage_tells_its_place_in_each_list_or_that_it_was_not_there(sessions):
    by_meaning = notes(3) + reports(3)
    index, hub_id = await hub_in_meaning_order(sessions, by_meaning)

    places = {p.text: (p.meaning_place, p.word_place) for p in await index.search("report r3", [hub_id])}

    assert places == {
        "note n1": (1, None),
        "note n2": (2, None),
        "note n3": (3, None),
        "report r3": (6, 1),
        "report r1": (4, 2),
        "report r2": (5, 3),
    }


async def test_a_passage_first_in_both_lists_is_given_first(sessions):
    by_meaning = ["report r2"] + notes(10) + reports(1)
    index, hub_id = await hub_in_meaning_order(sessions, by_meaning)

    given = await index.search("report r2", [hub_id])

    assert (given[0].text, given[0].meaning_place, given[0].word_place) == ("report r2", 1, 1)


async def test_only_the_twenty_best_of_each_list_take_part_in_the_joining(sessions):
    # The 100 passages after them keep "report" from being a common word of the hub.
    texts = notes(25) + reports(25)
    index, hub_id = await hub_in_meaning_order(sessions, texts, page=texts + [f"memo m{i}" for i in range(100)])

    joined = sorted(p.text for p in await index.search("report", [hub_id], limit=100))

    assert joined == sorted(notes(20) + reports(20))


async def test_a_question_sharing_no_word_with_the_hub_gets_the_eight_nearest_by_meaning_in_order(sessions):
    index, hub_id = await hub_in_meaning_order(sessions, notes(12))

    given = await index.search("what about zebras", [hub_id])

    assert [p.text for p in given] == notes(8)
    assert [(p.meaning_place, p.word_place) for p in given] == [(place, None) for place in range(1, 9)]


async def test_a_search_tells_the_nearest_distance_by_meaning_and_whether_word_search_found_any_before_the_joining(
    sessions,
):
    index, hub_id = await hub_in_meaning_order(sessions, notes(3) + reports(3))
    nearest = pytest.approx(1 - math.cos(math.radians(0.5)), abs=1e-6)  # "note n1"; vectors are stored in float32

    with_words = await index.search("report r3", [hub_id], limit=1)
    without_words = await index.search("what about zebras", [hub_id])

    # "note n1", the nearest by meaning, is not given: the joining put a passage of both lists first.
    assert [p.text for p in with_words] == ["report r1"]
    assert (with_words.nearest, with_words.by_words) == (nearest, True)
    assert (without_words.nearest, without_words.by_words) == (nearest, False)
    nothing = await index.search("anything", [])
    assert (nothing, nothing.nearest, nothing.by_words) == ([], None, False)


# ---------- wiring: content changes made over HTTP reach the index through the worker ----------


async def test_saving_and_deleting_content_over_http_keeps_the_index_in_step(sessions):
    async with wiki_client(sessions) as client:
        index = client.search_index
        await add_first_system_administrator(client, "wiring@test.com")
        token = await login(client, "wiring@test.com")
        headers = auth_header(token)
        hub_id = (await create_hub(client, token, "Wired"))["id"]
        hub = uuid.UUID(hub_id)
        pages_url = f"/hubs/{hub_id}/pages"

        # create
        created = await client.post(pages_url, headers=headers, json={"title": "T", "content": "red|green"})
        assert created.status_code == 201, created.text
        page_id = created.json()["id"]
        await run_the_worker(client)
        assert await indexed_texts(sessions, hub) == ["green", "red"]

        # save
        saved = await client.patch(f"{pages_url}/{page_id}", headers=headers, json={"content": "blue"})
        assert saved.status_code == 200, saved.text
        await run_the_worker(client)
        assert await indexed_texts(sessions, hub) == ["blue"]

        # restore the first version
        versions = (await client.get(f"{pages_url}/{page_id}/versions", headers=headers)).json()
        first = next(v for v in versions if v["version_number"] == 1)
        restored = await client.post(f"{pages_url}/{page_id}/versions/{first['id']}/restore", headers=headers)
        assert restored.status_code == 200, restored.text
        await run_the_worker(client)
        assert await indexed_texts(sessions, hub) == ["green", "red"]

        # upload and delete an attachment
        uploaded = await client.post(
            f"{pages_url}/{page_id}/attachments",
            headers=headers,
            files={"file": ("notes.txt", b"kiwi|plum", "text/plain")},
        )
        assert uploaded.status_code == 201, uploaded.text
        attachment_id = uploaded.json()["id"]
        await run_the_worker(client)
        assert await indexed_texts(sessions, hub) == ["green", "kiwi", "plum", "red"]

        removed = await client.delete(f"{pages_url}/{page_id}/attachments/{attachment_id}", headers=headers)
        assert removed.status_code == 204, removed.text
        assert await indexed_texts(sessions, hub) == ["green", "red"]

        # admin reindex rebuilds every current version, the starter page made with the first user's among them
        reindex = await client.post("/admin/reindex", headers=headers)
        assert reindex.status_code == 202, reindex.text
        assert reindex.json() == {"versions": 2}
        await run_the_worker(client)
        assert await indexed_texts(sessions, hub) == ["green", "red"]

        # delete the page
        deleted = await client.delete(f"{pages_url}/{page_id}", headers=headers)
        assert deleted.status_code == 204, deleted.text
        assert await indexed_texts(sessions, hub) == []


async def test_uploading_a_name_the_page_has_over_http_swaps_the_passages_for_the_new_versions(sessions):
    async with wiki_client(sessions) as client:
        await add_first_system_administrator(client, "versions@test.com")
        token = await login(client, "versions@test.com")
        headers = auth_header(token)
        hub_id = (await create_hub(client, token, "Versioned"))["id"]
        page = await client.post(f"/hubs/{hub_id}/pages", headers=headers, json={"title": "T", "content": ""})
        attachments_url = f"/hubs/{hub_id}/pages/{page.json()['id']}/attachments"

        for name, text in (("notes.txt", b"kiwi|plum"), ("NOTES.txt", b"pear")):
            uploaded = await client.post(attachments_url, headers=headers, files={"file": (name, text, "text/plain")})
            assert uploaded.status_code == 201, uploaded.text
            await run_the_worker(client)

        assert await indexed_texts(sessions, uuid.UUID(hub_id)) == ["pear"]


# ---------- archived hubs ----------


async def set_archived(sessions, hub_id: uuid.UUID, archived: bool = True) -> None:
    async with sessions() as session:
        archived_at = datetime(2026, 11, 17, 9, 30, tzinfo=timezone.utc) if archived else None
        await session.execute(update(Hub).where(Hub.id == hub_id).values(archived_at=archived_at))
        await session.commit()


async def test_making_a_page_version_current_in_an_archived_hub_changes_nothing_in_the_index(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "indexed before")
    await index_page(index, sessions, page_id)
    await set_page_content(sessions, page_id, "saved just before the archiving")
    never_indexed_id = await add_page(sessions, hub_id, "created just before the archiving")
    await set_archived(sessions, hub_id)

    outcomes = [await index_page(index, sessions, page_id), await index_page(index, sessions, never_indexed_id)]

    assert [o.status for o in outcomes] == ["archived", "archived"]
    assert await indexed_texts(sessions, hub_id) == ["indexed before"]


async def test_making_an_attachment_version_current_in_an_archived_hub_changes_nothing_in_the_index(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    indexed_id = await add_attachment(sessions, storage, page_id, b"indexed before", filename="old.txt")
    await index_attachment(index, sessions, indexed_id)
    late_id = await add_attachment(sessions, storage, page_id, b"uploaded just before the archiving")
    await set_archived(sessions, hub_id)
    downloads_before = storage.downloads

    outcomes = [
        await index_attachment(index, sessions, indexed_id),
        await index_attachment(index, sessions, late_id),
    ]

    assert [o.status for o in outcomes] == ["archived", "archived"]
    assert storage.downloads == downloads_before
    assert await indexed_texts(sessions, hub_id) == ["indexed before"]


async def test_a_hub_archived_while_a_version_is_made_current_is_left_as_it_was(sessions):
    storage = FakeStorageService()
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page before")
    attachment_id = await add_attachment(sessions, storage, page_id, b"file before")
    index = make_search_index(sessions, storage=storage)
    await index_page(index, sessions, page_id)
    await index_attachment(index, sessions, attachment_id)
    await set_page_content(sessions, page_id, "saved just before the archiving")

    class ArchivedWhileEmbedding:
        """Stands in for a slow provider: the hub is archived before it answers."""

        inner = fake_embedding()

        async def aembed_documents(self, texts):
            await set_archived(sessions, hub_id)
            return await self.inner.aembed_documents(texts)

        async def aembed_query(self, query):
            return await self.inner.aembed_query(query)

    slow = make_search_index(sessions, storage=storage, embedding=ArchivedWhileEmbedding())
    assert (await index_page(slow, sessions, page_id)).status == "archived"
    await set_archived(sessions, hub_id, False)
    assert (await index_attachment(slow, sessions, attachment_id)).status == "archived"

    assert await indexed_texts(sessions, hub_id) == ["file before", "page before"]


async def _hub_with_indexing_cut_off(client, sessions) -> tuple[dict, uuid.UUID, uuid.UUID]:
    """A hub whose index holds "red", "green" and "kiwi", while what is stored is by now "blue", "kiwi" and "plum".

    The page was saved again and a second attachment uploaded, and the indexing
    of both is still waiting. Returns the system administrator's headers, the
    hub and the page.
    """
    await add_first_system_administrator(client, "archiving@test.com")
    token = await login(client, "archiving@test.com")
    headers = auth_header(token)
    hub_id = (await create_hub(client, token, "Finished"))["id"]
    pages_url = f"/hubs/{hub_id}/pages"
    created = await client.post(pages_url, headers=headers, json={"title": "T", "content": "red|green"})
    assert created.status_code == 201, created.text
    page_id = uuid.UUID(created.json()["id"])
    await run_the_worker(client)
    uploaded = await client.post(
        f"{pages_url}/{page_id}/attachments", headers=headers, files={"file": ("old.txt", b"kiwi", "text/plain")}
    )
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)
    saved = await client.patch(f"{pages_url}/{page_id}", headers=headers, json={"content": "blue"})
    assert saved.status_code == 200, saved.text
    await add_attachment(sessions, client.storage, page_id, b"plum")
    assert await indexed_texts(sessions, uuid.UUID(hub_id)) == ["green", "kiwi", "red"]
    return headers, uuid.UUID(hub_id), page_id


async def test_archiving_a_hub_removes_no_passages_and_bringing_it_back_indexes_what_was_cut_off(sessions):
    async with wiki_client(sessions) as client:
        index = client.search_index
        headers, hub, page_id = await _hub_with_indexing_cut_off(client, sessions)

        archived = await client.post(f"/admin/hubs/{hub}/archive", headers=headers)
        assert archived.status_code == 200, archived.text
        assert await indexed_texts(sessions, hub) == ["green", "kiwi", "red"]

        # The indexing that was waiting comes to run only now.
        await run_the_worker(client)
        assert await indexed_texts(sessions, hub) == ["green", "kiwi", "red"]

        brought_back = await client.post(f"/admin/hubs/{hub}/bring-back", headers=headers)
        assert brought_back.status_code == 200, brought_back.text
        await run_the_worker(client)
        # The waiting save is indexed. "plum" was written current, straight into the database, with no passages:
        # bringing the hub back writes no work for a current version; only a rebuild makes its passages.
        assert await indexed_texts(sessions, hub) == ["blue", "kiwi"]
        assert [p.text for p in await index.search("blue", [hub], limit=1)] == ["blue"]


async def test_the_system_administrators_rebuild_covers_an_archived_hub(sessions):
    async with wiki_client(sessions) as client:
        index = client.search_index
        headers, hub, _ = await _hub_with_indexing_cut_off(client, sessions)
        assert (await client.post(f"/admin/hubs/{hub}/archive", headers=headers)).status_code == 200

        reindex = await client.post("/admin/reindex", headers=headers)

        assert reindex.status_code == 202, reindex.text
        await run_the_worker(client)
        # The current versions are rebuilt in the archived hub too; the saved page version is not made current there.
        assert await indexed_texts(sessions, hub) == ["green", "kiwi", "plum", "red"]


# ---------- FR-10: what the index itself never gives, whatever hubs it is handed ----------


async def everything_found(index, question: str, hub_ids) -> list[list[str]]:
    """What each of the three searches gives for `question` in `hub_ids`, as sorted text."""
    return [
        sorted(p.text for p in await index.search(question, hub_ids, limit=50)),
        sorted(p.text for p in await index.meaning_search(question, hub_ids, limit=50)),
        sorted(p.text for p in await index.word_search(question, hub_ids, limit=50)),
    ]


async def test_handed_every_hub_with_no_access_check_the_index_gives_only_current_passages_of_live_hubs(sessions):
    """The application's own hub filter is left out: the index is handed every hub of the wiki. What it never gives
    is decided in the database query itself."""
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    live_hub, archived_hub = await add_hub(sessions, "Live"), await add_hub(sessions, "Archived")
    edited_id = await add_page(sessions, live_hub, "old fact")
    await index_page(index, sessions, edited_id)
    await set_page_content(sessions, edited_id, "new fact")
    await index_page(index, sessions, edited_id)
    deleted_id = await add_page(sessions, live_hub, "deleted fact")
    await index_page(index, sessions, deleted_id)
    await set_pages_deleted(sessions, live_hub, [deleted_id], deleted=True)
    archived_page = await add_page(sessions, archived_hub, "archived fact")
    await index_page(index, sessions, archived_page)
    await index_attachment(index, sessions, await add_attachment(sessions, storage, archived_page, b"archived file"))
    await set_archived(sessions, archived_hub)

    every_hub = [live_hub, archived_hub]
    assert await everything_found(index, "fact file", every_hub) == [["new fact"]] * 3
    assert await everything_found(index, "fact file", [archived_hub]) == [[], [], []]

    # Brought back, the archived hub is found again at once: its passages were kept.
    await set_archived(sessions, archived_hub, False)
    assert await everything_found(index, "fact file", [archived_hub]) == [["archived fact", "archived file"]] * 3


async def test_both_searches_of_a_question_read_the_index_as_it_was_at_one_moment(sessions, monkeypatch):
    """A page deleted between the search by meaning and the word search is in both lists or in neither: the two
    read one snapshot, so a question is never answered from a mix of two moments."""
    from course_work.services.search_index import _index

    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "tea report")
    await index_page(index, sessions, page_id)
    by_meaning = _index.nearest_passages

    async def deleted_meanwhile(*args, **kwargs):
        found = await by_meaning(*args, **kwargs)
        await set_pages_deleted(sessions, hub_id, [page_id], deleted=True)
        return found

    monkeypatch.setattr(_index, "nearest_passages", deleted_meanwhile)
    found = await index.search("tea report", [hub_id])

    assert [(p.text, p.meaning_place, p.word_place) for p in found] == [("tea report", 1, 1)]
    assert found.by_words
    # The next question reads the index after the deletion.
    monkeypatch.setattr(_index, "nearest_passages", by_meaning)
    assert await index.search("tea report", [hub_id]) == []


# ---------- internal seams: vector padding and file-kind routing ----------


def test_pad_vector_pads_or_truncates_to_the_stored_width():
    from course_work.models import MAX_EMBEDDING_DIM
    from course_work.services.search_index._vectors import pad_vector

    padded = pad_vector([1.0, 2.0, 3.0])
    assert len(padded) == MAX_EMBEDDING_DIM
    assert padded[:3] == [1.0, 2.0, 3.0]
    assert all(v == 0.0 for v in padded[3:])

    exact = [float(i) for i in range(MAX_EMBEDDING_DIM)]
    assert pad_vector(exact) == exact
    assert pad_vector(exact + [1.0] * 10) == exact


def test_pad_vector_accepts_what_providers_return():
    import numpy as np

    from course_work.models import MAX_EMBEDDING_DIM
    from course_work.services.search_index._vectors import pad_vector

    from_numpy = pad_vector(np.array([1.0, 2.0, 3.0]))
    assert isinstance(from_numpy, list)
    assert from_numpy[:3] == [1.0, 2.0, 3.0]
    assert pad_vector("[1.0, 2.0, 3.0]")[:3] == [1.0, 2.0, 3.0]
    assert pad_vector(None) == [0.0] * MAX_EMBEDDING_DIM


def test_the_extractor_has_a_reading_for_every_searchable_attachment_type_and_none_for_the_others(monkeypatch):
    from course_work.services.attachments import ATTACHMENT_TYPES
    from course_work.services.search_index import DoclingExtractor, ExtractionError
    from course_work.services.search_index import _extractor

    # Docling stands aside: every file it is handed reads as one passage.
    monkeypatch.setattr(_extractor, "_convert_and_chunk", lambda content, suffix, what: ["read"])
    extractor = DoclingExtractor()

    for kind in ATTACHMENT_TYPES:
        if kind.searchable:
            assert extractor.file(b"bytes", kind.content_type, "thing") == ["read"], kind.content_type
        else:
            with pytest.raises(ExtractionError):
                extractor.file(b"bytes", kind.content_type, "thing")
    with pytest.raises(ExtractionError):
        extractor.file(b"<svg/>", "image/svg+xml", "thing")


# ---------- the HNSW index ----------


QUESTION = [1.0] + [0.0] * 15


async def _current_passage_behind_300_old_ones(sessions) -> uuid.UUID:
    """A hub whose page's old version holds 300 passages right by QUESTION and whose current version holds one
    farther, "current text"; its id."""
    from course_work.services.search_index._vectors import pad_vector

    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "current text")
    async with sessions() as session:
        current = await session.scalar(select(Page.current_version_id).where(Page.id == page_id))
        old = PageVersion(page_id=page_id, version_number=0, title="Page", content="old text", has_been_current=True)
        session.add(old)
        await session.flush()
        passage = lambda version, position, content, vector: PageChunk(  # noqa: E731
            page_id=page_id, hub_id=hub_id, chunk_index=position, content=content, page_version_id=version,
            embedding=pad_vector(vector), dimension=16, embedding_provider="local", embedding_model="fake-embedding",
            words=[],
        )
        # Each a little apart: the index keeps equal vectors as one.
        session.add_all(
            passage(old.id, position, "old text", [1.0, 0.0, position / 1000] + [0.0] * 13) for position in range(300)
        )
        session.add(passage(current, 0, "current text", [1.0, 1.0] + [0.0] * 14))
        await session.commit()
    return hub_id


async def _nearest_through_the_index(
    session, hub_id: uuid.UUID, *, walked_on: bool = True
) -> tuple[list[str], str, int]:
    """The text `nearest_passages` finds nearest to QUESTION in the hub, the index forced as with many passages, the plan
    of its first query and how many queries it ran. Unless `walked_on`, the search's iterative scan is left out."""
    from sqlalchemy import text

    from course_work.services.ai.model_giver import Choice
    from course_work.services.search_index._ranking import nearest_passages
    from course_work.services.search_index._vectors import pad_vector

    await session.execute(text("ANALYZE page_chunks"))
    # A table this small is cheaper to sort than to walk an index; as with many passages, the index is taken.
    await session.execute(text("SET LOCAL enable_seqscan = off"))
    await session.execute(text("SET LOCAL enable_sort = off"))
    asked = []
    execute = session.execute

    async def remembering(statement, params=None, **kwargs):
        if "<=>" in str(statement):
            asked.append((statement, params))
        if not walked_on and "hnsw.iterative_scan" in str(statement):
            return None
        return await execute(statement, params, **kwargs)

    session.execute = remembering
    found = await nearest_passages(session, [hub_id], pad_vector(QUESTION), 16, Choice("local", "fake-embedding"), 1)
    statement, params = asked[0]
    plan = "\n".join((await execute(text(f"EXPLAIN {statement.text}"), params)).scalars())
    return [p.text for p in found], plan, len(asked)


async def test_through_the_index_a_hub_finds_its_current_passage_behind_hundreds_of_nearer_ones_the_filters_drop(
    sessions,
):
    """Read through the HNSW index, whose first 40 candidates are all of the old version, the current passage is
    still found."""
    hub_id = await _current_passage_behind_300_old_ones(sessions)

    async with sessions() as session:
        found, plan, queries = await _nearest_through_the_index(session, hub_id)

    assert "page_chunks_embedding_hnsw" in plan
    assert found == ["current text"]
    assert queries == 1  # the index alone found it


async def test_when_the_index_stops_short_of_the_hubs_passages_every_passage_is_read_instead(sessions):
    """The index gives one candidate, of the old version, and stops, as it does past hnsw.max_scan_tuples on a large
    index: the search reads every passage and finds the current one all the same."""
    from sqlalchemy import text

    hub_id = await _current_passage_behind_300_old_ones(sessions)

    async with sessions() as session:
        await session.execute(text("SET LOCAL hnsw.ef_search = 1"))
        found, _, queries = await _nearest_through_the_index(session, hub_id, walked_on=False)

    assert found == ["current text"]
    assert queries == 2
