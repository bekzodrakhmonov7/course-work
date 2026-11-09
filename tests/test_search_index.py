"""The search index, tested through its interface: sync_page, sync_attachment, rebuild, search.

Every test runs on in-memory SQLite. Set WIKI_TEST_DATABASE_URL to a Postgres
database that has the pgvector extension available (for example
postgresql://postgres:postgres@localhost:5432/postgres) to run the same tests
against the production ranking path as well; each run works in a throwaway
schema and drops it afterwards.
"""

import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

os.environ.setdefault("WIKI_JWT_SECRET_KEY", "a" * 64)

from course_work.database import Base
from course_work.deps import get_db, get_search_index, get_storage
from course_work.main import create_app
from course_work.models import Attachment, Hub, Page
from tests.fakes import (
    FailingEmbedding,
    FakeExtractor,
    FakeStorageService,
    fake_embedding,
    make_search_index,
)


# ---------- database: SQLite always, Postgres on request ----------


@pytest.fixture(params=["sqlite", "postgres"])
async def sessions(request):
    if request.param == "sqlite":
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
        await engine.dispose()
        return

    url = os.environ.get("WIKI_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set WIKI_TEST_DATABASE_URL to run against Postgres with pgvector")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    schema = f"search_index_test_{uuid.uuid4().hex[:12]}"
    admin = create_async_engine(url)
    async with admin.begin() as connection:
        await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    # Tables go into the throwaway schema; the vector type is found in the
    # schema the extension lives in (public locally, extensions on Supabase).
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": f"{schema},public,extensions"}}
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


# ---------- seeding content directly in the database ----------


async def add_hub(sessions, name: str = "Hub") -> uuid.UUID:
    async with sessions() as session:
        hub = Hub(name=name)
        session.add(hub)
        await session.commit()
        return hub.id


async def add_page(sessions, hub_id: uuid.UUID, content: str, title: str = "Page") -> uuid.UUID:
    async with sessions() as session:
        page = Page(hub_id=hub_id, title=title, content=content)
        session.add(page)
        await session.commit()
        return page.id


async def add_attachment(
    sessions,
    storage: FakeStorageService,
    page_id: uuid.UUID,
    data: bytes,
    content_type: str = "text/plain",
    filename: str = "notes.txt",
) -> uuid.UUID:
    attachment_id = uuid.uuid4()
    path = f"{page_id}/{attachment_id}/{filename}"
    await storage.upload_file(path, data, content_type)
    async with sessions() as session:
        session.add(
            Attachment(
                id=attachment_id,
                page_id=page_id,
                filename=filename,
                content_type=content_type,
                file_size=len(data),
                storage_path=path,
            )
        )
        await session.commit()
    return attachment_id


async def set_page_content(sessions, page_id: uuid.UUID, content: str) -> None:
    async with sessions() as session:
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


async def indexed_texts(index, hub_id: uuid.UUID) -> list[str]:
    """Every passage the index holds for a hub, as sorted text."""
    return sorted(p.text for p in await index.search("anything", [hub_id], limit=50))


# ---------- sync_page ----------


async def test_a_synced_page_is_found_by_its_text(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "Quillport is the capital|Bananas are yellow|Tiptap is an editor")

    outcome = await index.sync_page(page_id)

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


async def test_syncing_again_replaces_the_old_passages(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "first|second")
    await index.sync_page(page_id)

    await set_page_content(sessions, page_id, "only")
    outcome = await index.sync_page(page_id)

    assert (outcome.status, outcome.passages) == ("indexed", 1)
    assert await indexed_texts(index, hub_id) == ["only"]


async def test_a_page_with_no_text_is_cleared_from_the_index(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "something")
    await index.sync_page(page_id)

    await set_page_content(sessions, page_id, "")
    outcome = await index.sync_page(page_id)

    assert outcome.status == "cleared"
    assert await indexed_texts(index, hub_id) == []


async def test_failed_extraction_keeps_the_old_passages(sessions):
    extractor = FakeExtractor()
    index = make_search_index(sessions, extractor=extractor)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "kept one|kept two")
    await index.sync_page(page_id)

    await set_page_content(sessions, page_id, "new text")
    extractor.fail = True
    outcome = await index.sync_page(page_id)

    assert outcome.status == "failed"
    assert outcome.reason
    assert await indexed_texts(index, hub_id) == ["kept one", "kept two"]


async def test_a_rate_limited_embedding_provider_keeps_the_old_passages(sessions):
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "kept one|kept two")
    await make_search_index(sessions).sync_page(page_id)

    await set_page_content(sessions, page_id, "new text")
    limited = make_search_index(sessions, embedding=FailingEmbedding(size=16))
    outcome = await limited.sync_page(page_id)

    assert outcome.status == "failed"
    assert outcome.passages == 0
    assert await indexed_texts(make_search_index(sessions), hub_id) == ["kept one", "kept two"]


async def test_without_an_embedding_model_sync_fails_and_search_finds_nothing(sessions):
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "some text")
    await make_search_index(sessions).sync_page(page_id)

    unconfigured = make_search_index(sessions, embedding=None)

    assert (await unconfigured.sync_page(page_id)).status == "failed"
    assert await unconfigured.search("some text", [hub_id]) == []
    assert await indexed_texts(make_search_index(sessions), hub_id) == ["some text"]


async def test_syncing_a_deleted_page_removes_all_its_passages(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    attachment_id = await add_attachment(sessions, storage, page_id, b"file text")
    other_page_id = await add_page(sessions, hub_id, "survivor")
    await index.sync_page(page_id)
    await index.sync_attachment(attachment_id)
    await index.sync_page(other_page_id)

    await remove_page(sessions, page_id)
    outcome = await index.sync_page(page_id)

    assert outcome.status == "removed"
    assert await indexed_texts(index, hub_id) == ["survivor"]


async def test_a_page_saved_again_during_a_sync_is_left_to_the_newer_sync(sessions):
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "version one")
    await make_search_index(sessions).sync_page(page_id)
    await set_page_content(sessions, page_id, "version two")

    class SavedAgainWhileEmbedding:
        """Stands in for a slow provider: the page is saved again before it answers."""

        inner = fake_embedding()

        async def aembed_documents(self, texts):
            await set_page_content(sessions, page_id, "version three")
            return await self.inner.aembed_documents(texts)

        async def aembed_query(self, query):
            return await self.inner.aembed_query(query)

    slow = make_search_index(sessions, embedding=SavedAgainWhileEmbedding())
    outcome = await slow.sync_page(page_id)

    assert outcome.status == "superseded"
    assert await indexed_texts(slow, hub_id) == ["version one"]


async def test_syncing_a_page_does_not_touch_its_attachments(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    attachment_id = await add_attachment(sessions, storage, page_id, b"file text")
    await index.sync_attachment(attachment_id)
    downloads_before = storage.downloads

    await set_page_content(sessions, page_id, "page text edited")
    await index.sync_page(page_id)

    assert storage.downloads == downloads_before
    assert await indexed_texts(index, hub_id) == ["file text", "page text edited"]


# ---------- sync_attachment ----------


async def test_a_synced_attachment_is_found_by_its_text(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    await index.sync_page(page_id)
    attachment_id = await add_attachment(sessions, storage, page_id, b"kiwi is green|plum is purple")

    outcome = await index.sync_attachment(attachment_id)

    assert (outcome.status, outcome.passages) == ("indexed", 2)
    nearest = (await index.search("plum is purple", [hub_id]))[0]
    assert nearest.text == "plum is purple"
    assert (nearest.source_type, nearest.attachment_id) == ("attachment", attachment_id)
    assert (nearest.page_id, nearest.hub_id) == (page_id, hub_id)
    assert await indexed_texts(index, hub_id) == ["kiwi is green", "page text", "plum is purple"]


async def test_an_attachment_with_no_text_holds_no_passages(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    attachment_id = await add_attachment(
        sessions, storage, page_id, b"\x89PNG", content_type="image/png", filename="logo.png"
    )

    outcome = await index.sync_attachment(attachment_id)

    assert outcome.status == "cleared"
    assert await indexed_texts(index, hub_id) == []


async def test_a_failed_download_keeps_the_old_passages(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "")
    attachment_id = await add_attachment(sessions, storage, page_id, b"file text")
    await index.sync_attachment(attachment_id)

    storage.fail_downloads = True
    outcome = await index.sync_attachment(attachment_id)

    assert outcome.status == "failed"
    assert await indexed_texts(index, hub_id) == ["file text"]


async def test_syncing_a_deleted_attachment_removes_only_its_passages(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "page text")
    gone_id = await add_attachment(sessions, storage, page_id, b"gone file", filename="gone.txt")
    kept_id = await add_attachment(sessions, storage, page_id, b"kept file", filename="kept.txt")
    await index.sync_page(page_id)
    await index.sync_attachment(gone_id)
    await index.sync_attachment(kept_id)

    await remove_attachment(sessions, gone_id)
    outcome = await index.sync_attachment(gone_id)

    assert outcome.status == "removed"
    assert await indexed_texts(index, hub_id) == ["kept file", "page text"]


# ---------- rebuild ----------


async def test_rebuild_syncs_every_page_and_its_attachments(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    first_id = await add_page(sessions, hub_id, "first page|more of it")
    second_id = await add_page(sessions, hub_id, "second page")
    await add_attachment(sessions, storage, second_id, b"its file")

    outcomes = {o.page_id: o for o in await index.rebuild()}

    assert set(outcomes) == {first_id, second_id}
    assert (outcomes[first_id].ok, outcomes[first_id].passages) == (True, 2)
    assert (outcomes[second_id].ok, outcomes[second_id].passages) == (True, 2)
    assert await indexed_texts(index, hub_id) == ["first page", "its file", "more of it", "second page"]


async def test_rebuild_reports_a_failing_page_and_carries_on(sessions):
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)
    hub_id = await add_hub(sessions)
    broken_id = await add_page(sessions, hub_id, "broken page")
    await add_attachment(sessions, storage, broken_id, b"unreachable file")
    storage._files.clear()  # the bytes are gone from storage; the row is not
    healthy_id = await add_page(sessions, hub_id, "healthy page")

    outcomes = {o.page_id: o for o in await index.rebuild()}

    assert outcomes[broken_id].ok is False
    assert outcomes[broken_id].error
    assert outcomes[healthy_id].ok is True
    assert await indexed_texts(index, hub_id) == ["broken page", "healthy page"]


# ---------- search ----------


async def test_search_stays_inside_the_hubs_it_is_given(sessions):
    index = make_search_index(sessions)
    open_hub = await add_hub(sessions, "Open")
    private_hub = await add_hub(sessions, "Private")
    await index.sync_page(await add_page(sessions, open_hub, "open text"))
    await index.sync_page(await add_page(sessions, private_hub, "secret text"))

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


async def test_search_returns_at_most_the_requested_number_nearest_first(sessions):
    index = make_search_index(sessions)
    hub_id = await add_hub(sessions)
    await index.sync_page(await add_page(sessions, hub_id, "one|two|three|four"))

    found = await index.search("three", [hub_id], limit=3)

    assert len(found) == 3
    assert found[0].text == "three"
    assert [p.distance for p in found] == sorted(p.distance for p in found)


async def test_passages_from_another_embedding_model_are_not_candidates(sessions):
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, "old model passage")
    await make_search_index(sessions, embedding=fake_embedding(size=32)).sync_page(page_id)

    other_model = make_search_index(sessions, embedding=fake_embedding(size=16))
    same_model = make_search_index(sessions, embedding=fake_embedding(size=32))

    assert await other_model.search("old model passage", [hub_id]) == []
    assert [p.text for p in await same_model.search("old model passage", [hub_id])] == ["old model passage"]


# ---------- wiring: content changes made over HTTP reach the index ----------


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_saving_and_deleting_content_over_http_keeps_the_index_in_step():
    engine = create_async_engine(
        "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    storage = FakeStorageService()
    index = make_search_index(sessions, storage=storage)

    async def override_get_db():
        async with sessions() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_search_index] = lambda: index
    app.dependency_overrides[get_storage] = lambda: (lambda: storage)
    app.state.limiter.reset()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        registered = await client.post(
            "/auth/register",
            json={"email": "wiring@test.com", "password": "long-secure-password", "full_name": "Wiring"},
        )
        assert registered.status_code == 201, registered.text
        login = await client.post(
            "/auth/token", data={"username": "wiring@test.com", "password": "long-secure-password"}
        )
        headers = auth_header(login.json()["access_token"])
        hub_id = (await client.post("/hubs", headers=headers, json={"name": "Wired"})).json()["id"]
        hub = uuid.UUID(hub_id)
        pages_url = f"/hubs/{hub_id}/pages"

        # create
        created = await client.post(pages_url, headers=headers, json={"title": "T", "content": "red|green"})
        assert created.status_code == 201, created.text
        page_id = created.json()["id"]
        assert await indexed_texts(index, hub) == ["green", "red"]

        # save
        saved = await client.patch(f"{pages_url}/{page_id}", headers=headers, json={"content": "blue"})
        assert saved.status_code == 200, saved.text
        assert await indexed_texts(index, hub) == ["blue"]

        # restore the first version
        versions = (await client.get(f"{pages_url}/{page_id}/versions", headers=headers)).json()
        first = next(v for v in versions if v["version_number"] == 1)
        restored = await client.post(f"{pages_url}/{page_id}/versions/{first['id']}/restore", headers=headers)
        assert restored.status_code == 200, restored.text
        assert await indexed_texts(index, hub) == ["green", "red"]

        # upload and delete an attachment
        uploaded = await client.post(
            f"{pages_url}/{page_id}/attachments",
            headers=headers,
            files={"file": ("notes.txt", b"kiwi|plum", "text/plain")},
        )
        assert uploaded.status_code == 201, uploaded.text
        attachment_id = uploaded.json()["id"]
        assert await indexed_texts(index, hub) == ["green", "kiwi", "plum", "red"]

        removed = await client.delete(f"{pages_url}/{page_id}/attachments/{attachment_id}", headers=headers)
        assert removed.status_code == 204, removed.text
        assert await indexed_texts(index, hub) == ["green", "red"]

        # admin reindex reports every page, including the starter page made at registration
        reindex = await client.post("/admin/reindex", headers=headers)
        assert reindex.status_code == 200, reindex.text
        body = reindex.json()
        assert body["total_pages"] == 2
        assert (body["reindexed"], body["failed"]) == (2, 0)
        assert {r["status"] for r in body["results"]} == {"ok"}

        # delete the page
        deleted = await client.delete(f"{pages_url}/{page_id}", headers=headers)
        assert deleted.status_code == 204, deleted.text
        assert await indexed_texts(index, hub) == []

    await engine.dispose()


# ---------- internal seams: vector maths and file-kind routing ----------


def test_cosine_distance_matches_pgvector_semantics():
    from course_work.services.search_index._vectors import cosine_distance

    assert cosine_distance([1.0, 0.0], [1.0, 0.0]) == pytest.approx(0.0)
    assert cosine_distance([1.0, 0.0], [0.0, 1.0]) == pytest.approx(1.0)
    assert cosine_distance([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(2.0)
    # Zero padding does not change the angle; a zero vector has no direction.
    assert cosine_distance([1.0, 2.0], [1.0, 2.0, 0.0, 0.0]) == pytest.approx(0.0)
    assert cosine_distance([0.0, 0.0], [1.0, 0.0]) == 1.0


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


def test_the_extractor_reads_text_from_documents_and_from_no_other_attachment_type():
    from course_work.services.attachments import ATTACHMENT_TYPES
    from course_work.services.search_index import DoclingExtractor

    accepted = {kind.content_type for kind in ATTACHMENT_TYPES}
    images = {kind.content_type for kind in ATTACHMENT_TYPES if kind.is_image}
    without_text = images | {"application/rtf", "application/msword"}

    # What may be an attachment is decided by the attachment types; the
    # extractor only knows which of them it can read.
    assert DoclingExtractor.READS == accepted - without_text

    extractor = DoclingExtractor()
    for content_type in sorted(without_text) + ["image/svg+xml", "application/x-msdownload"]:
        assert extractor.file(b"bytes", content_type, "thing") == []
