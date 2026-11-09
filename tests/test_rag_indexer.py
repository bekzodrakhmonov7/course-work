import pytest
import uuid
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from unittest.mock import AsyncMock, patch

import os
os.environ.setdefault("WIKI_JWT_SECRET_KEY", "a" * 64)

from course_work.database import Base
from course_work.deps import get_db
from course_work.main import create_app
from course_work.models import PageChunk


@pytest.fixture
async def client_and_session():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with testing_session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    if hasattr(app.state, "limiter") and hasattr(app.state.limiter, "reset"):
        app.state.limiter.reset()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client, testing_session

    await engine.dispose()


async def register(client: AsyncClient, email: str, password: str = "long-secure-password") -> dict:
    response = await client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": email.split("@")[0]},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def login(client: AsyncClient, email: str, password: str = "long-secure-password") -> str:
    response = await client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------- Extractor routing tests ----------


def test_content_type_routing():
    from course_work.services.rag.extractor import _DOCLING_TYPES, _IMAGE_TYPES, _UNSUPPORTED_TYPES

    assert "application/pdf" in _DOCLING_TYPES
    assert "text/html" in _DOCLING_TYPES
    assert "image/png" in _IMAGE_TYPES
    assert "application/rtf" in _UNSUPPORTED_TYPES
    assert "application/msword" in _UNSUPPORTED_TYPES


# ---------- Pad vector test ----------


def testpad_vector():
    from course_work.services.rag.vectors import pad_vector
    from course_work.models import MAX_EMBEDDING_DIM

    short = [1.0, 2.0, 3.0]
    padded = pad_vector(short)
    assert len(padded) == MAX_EMBEDDING_DIM
    assert padded[:3] == [1.0, 2.0, 3.0]
    assert all(v == 0.0 for v in padded[3:])

    exact = [float(i) for i in range(MAX_EMBEDDING_DIM)]
    padded_exact = pad_vector(exact)
    assert len(padded_exact) == MAX_EMBEDDING_DIM
    assert padded_exact == exact

    long = [float(i) for i in range(MAX_EMBEDDING_DIM + 10)]
    padded_long = pad_vector(long)
    assert len(padded_long) == MAX_EMBEDDING_DIM
    assert padded_long == exact


def testpad_vector_numpy_array():
    """pad_vector must accept numpy arrays (converts via .tolist())."""
    import numpy as np
    from course_work.services.rag.vectors import pad_vector
    from course_work.models import MAX_EMBEDDING_DIM

    arr = np.array([1.0, 2.0, 3.0])
    padded = pad_vector(arr)
    assert len(padded) == MAX_EMBEDDING_DIM
    assert padded[:3] == [1.0, 2.0, 3.0]
    assert all(v == 0.0 for v in padded[3:])
    assert isinstance(padded, list)


def testpad_vector_string_json():
    """pad_vector must accept a JSON string representation."""
    from course_work.services.rag.vectors import pad_vector
    from course_work.models import MAX_EMBEDDING_DIM

    padded = pad_vector("[1.0, 2.0, 3.0]")
    assert len(padded) == MAX_EMBEDDING_DIM
    assert padded[:3] == [1.0, 2.0, 3.0]


def testpad_vector_none():
    """pad_vector must accept None (returns all zeros)."""
    from course_work.services.rag.vectors import pad_vector
    from course_work.models import MAX_EMBEDDING_DIM

    padded = pad_vector(None)
    assert len(padded) == MAX_EMBEDDING_DIM
    assert all(v == 0.0 for v in padded)


# ---------- Indexer tests (mocked extractors + embeddings) ----------


async def test_index_page_content_creates_chunks(client_and_session):
    client, testing_session = client_and_session
    await register(client, "rag1@test.com")
    token = await login(client, "rag1@test.com")

    hub_resp = await client.post("/hubs", headers=auth_header(token), json={"name": "RAG Hub", "description": "test"})
    assert hub_resp.status_code == 201
    hub_id = hub_resp.json()["id"]

    page_resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": "Test Page", "content": "<p>Hello world</p>"},
    )
    assert page_resp.status_code == 201
    page_id = page_resp.json()["id"]

    mock_chunks = ["Chunk one", "Chunk two", "Chunk three"]

    with patch("course_work.services.rag.indexer.extract_and_chunk_html", return_value=mock_chunks):
        with patch("course_work.services.rag.indexer.get_embedding") as mock_emb:
            from langchain_core.embeddings import DeterministicFakeEmbedding
            mock_emb.return_value = DeterministicFakeEmbedding(size=1536)

            from course_work.services.rag.indexer import index_page_content
            from course_work.models import Page

            async with testing_session() as session:
                page = await session.get(Page, uuid.UUID(page_id))
                count = await index_page_content(session, page)
                assert count == 3

            async with testing_session() as session:
                chunks = await session.scalars(
                    select(PageChunk).where(PageChunk.page_id == uuid.UUID(page_id), PageChunk.source_type == "page")
                )
                chunk_list = list(chunks)
                assert len(chunk_list) == 3
                assert chunk_list[0].content == "Chunk one"
                assert                 chunk_list[0].hub_id == uuid.UUID(hub_id)
                assert chunk_list[0].chunk_index == 0
                assert chunk_list[0].dimension == 1536
                assert chunk_list[1].content == "Chunk two"
                assert chunk_list[2].content == "Chunk three"


async def test_reindex_page_replaces_old_chunks(client_and_session):
    client, testing_session = client_and_session
    await register(client, "rag2@test.com")
    token = await login(client, "rag2@test.com")

    hub_resp = await client.post("/hubs", headers=auth_header(token), json={"name": "RAG Hub 2", "description": "test"})
    hub_id = hub_resp.json()["id"]

    page_resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": "Test Page 2", "content": "<p>Initial</p>"},
    )
    page_id = page_resp.json()["id"]

    with patch("course_work.services.rag.indexer.extract_and_chunk_html", return_value=["A", "B"]):
        with patch("course_work.services.rag.indexer.get_embedding") as mock_emb:
            from langchain_core.embeddings import DeterministicFakeEmbedding
            mock_emb.return_value = DeterministicFakeEmbedding(size=1536)

            from course_work.services.rag.indexer import index_page_content
            from course_work.models import Page

            async with testing_session() as session:
                page = await session.get(Page, uuid.UUID(page_id))
                await index_page_content(session, page)

    async with testing_session() as session:
        chunks = list(await session.scalars(select(PageChunk).where(PageChunk.page_id == uuid.UUID(page_id))))
        assert len(chunks) == 2

    with patch("course_work.services.rag.indexer.extract_and_chunk_html", return_value=["Only"]):
        with patch("course_work.services.rag.indexer.get_embedding") as mock_emb:
            mock_emb.return_value = DeterministicFakeEmbedding(size=1536)

            from course_work.services.rag.indexer import index_page_content
            from course_work.models import Page

            async with testing_session() as session:
                page = await session.get(Page, uuid.UUID(page_id))
                await index_page_content(session, page)

    async with testing_session() as session:
        chunks = list(await session.scalars(select(PageChunk).where(PageChunk.page_id == uuid.UUID(page_id))))
        assert len(chunks) == 1
        assert chunks[0].content == "Only"


async def test_delete_page_chunks_removes_all(client_and_session):
    client, testing_session = client_and_session
    await register(client, "rag3@test.com")
    token = await login(client, "rag3@test.com")

    hub_resp = await client.post("/hubs", headers=auth_header(token), json={"name": "RAG Hub 3", "description": "test"})
    hub_id = hub_resp.json()["id"]

    page_resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": "Test Page 3", "content": "<p>Content</p>"},
    )
    page_id = page_resp.json()["id"]

    with patch("course_work.services.rag.indexer.extract_and_chunk_html", return_value=["X", "Y"]):
        with patch("course_work.services.rag.indexer.get_embedding") as mock_emb:
            from langchain_core.embeddings import DeterministicFakeEmbedding
            mock_emb.return_value = DeterministicFakeEmbedding(size=1536)

            from course_work.services.rag.indexer import index_page_content, delete_page_chunks
            from course_work.models import Page

            async with testing_session() as session:
                page = await session.get(Page, uuid.UUID(page_id))
                await index_page_content(session, page)

            async with testing_session() as session:
                chunks = list(await session.scalars(select(PageChunk).where(PageChunk.page_id == uuid.UUID(page_id))))
                assert len(chunks) == 2

            async with testing_session() as session:
                await delete_page_chunks(session, uuid.UUID(page_id))

            async with testing_session() as session:
                chunks = list(await session.scalars(select(PageChunk).where(PageChunk.page_id == uuid.UUID(page_id))))
                assert len(chunks) == 0


async def test_no_embedding_model_configured_graceful(client_and_session):
    client, testing_session = client_and_session
    await register(client, "rag4@test.com")
    token = await login(client, "rag4@test.com")

    hub_resp = await client.post("/hubs", headers=auth_header(token), json={"name": "RAG Hub 4", "description": "test"})
    hub_id = hub_resp.json()["id"]

    page_resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": "Test Page 4", "content": "<p>Content</p>"},
    )
    page_id = page_resp.json()["id"]

    with patch("course_work.services.rag.indexer.extract_and_chunk_html", return_value=["A", "B"]):
        with patch("course_work.services.rag.indexer.get_embedding") as mock_emb:
            mock_emb.return_value = None

            from course_work.services.rag.indexer import index_page_content
            from course_work.models import Page

            async with testing_session() as session:
                page = await session.get(Page, uuid.UUID(page_id))
                with pytest.raises(RuntimeError, match="No embedding model configured"):
                    await index_page_content(session, page)


# ---------- Retriever tests (real HubScopedRetriever, fake embeddings) ----------


def test_cosine_distance_matches_pgvector_semantics():
    from course_work.services.rag.vectors import cosine_distance

    assert cosine_distance([1.0, 0.0], [1.0, 0.0]) == pytest.approx(0.0)
    assert cosine_distance([1.0, 0.0], [0.0, 1.0]) == pytest.approx(1.0)
    assert cosine_distance([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(2.0)
    # Zero padding does not change the angle; a zero vector has no direction.
    assert cosine_distance([1.0, 2.0], [1.0, 2.0, 0.0, 0.0]) == pytest.approx(0.0)
    assert cosine_distance([0.0, 0.0], [1.0, 0.0]) == 1.0


async def _hub_with_indexed_page(client, testing_session, token, hub_name, chunk_texts, embedding):
    """Create a hub with one page and index `chunk_texts` for it with `embedding`."""
    from course_work.models import Page
    from course_work.services.rag.indexer import index_page_content

    hub_resp = await client.post("/hubs", headers=auth_header(token), json={"name": hub_name, "description": "test"})
    assert hub_resp.status_code == 201, hub_resp.text
    hub_id = hub_resp.json()["id"]
    page_resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": f"{hub_name} page", "content": "<p>stored</p>"},
    )
    assert page_resp.status_code == 201, page_resp.text
    page_id = page_resp.json()["id"]

    with patch("course_work.services.rag.indexer.extract_and_chunk_html", return_value=chunk_texts):
        with patch("course_work.services.rag.indexer.get_embedding", return_value=embedding):
            async with testing_session() as session:
                page = await session.get(Page, uuid.UUID(page_id))
                assert await index_page_content(session, page) == len(chunk_texts)
    return hub_id, page_id


async def test_retriever_ranks_the_matching_chunk_first(client_and_session):
    """The whole retrieval path runs on SQLite: embed the query, rank chunks, build documents."""
    from langchain_core.embeddings import DeterministicFakeEmbedding
    from course_work.models import User
    from course_work.services.rag.retriever import HubScopedRetriever

    client, testing_session = client_and_session
    await register(client, "ret1@test.com")
    token = await login(client, "ret1@test.com")
    embedding = DeterministicFakeEmbedding(size=64)
    texts = ["The capital of Testland is Quillport.", "Bananas are yellow.", "Tiptap is an editor."]
    hub_id, page_id = await _hub_with_indexed_page(client, testing_session, token, "Ret Hub", texts, embedding)

    with patch("course_work.services.rag.retriever.get_embedding", return_value=embedding):
        async with testing_session() as session:
            user = await session.scalar(select(User).where(User.email == "ret1@test.com"))
            retriever = HubScopedRetriever(session=session, user=user, top_k=2, hub_scope=uuid.UUID(hub_id))
            # The fake embedding maps equal text to equal vectors, so the exact chunk is nearest.
            docs = await retriever._aget_relevant_documents("Bananas are yellow.")

    assert len(docs) == 2
    assert docs[0].page_content == "Bananas are yellow."
    assert docs[0].metadata["score"] == pytest.approx(0.0, abs=1e-9)
    assert docs[0].metadata["score"] <= docs[1].metadata["score"]
    assert docs[0].metadata["page_id"] == page_id
    assert docs[0].metadata["hub_id"] == hub_id
    assert docs[0].metadata["source_type"] == "page"
    assert docs[0].metadata["attachment_id"] is None


async def test_retriever_matches_on_the_real_vector_length(client_and_session):
    """Chunks stored with another model's vector length are not candidates."""
    from langchain_core.embeddings import DeterministicFakeEmbedding
    from course_work.models import User
    from course_work.services.rag.retriever import HubScopedRetriever

    client, testing_session = client_and_session
    await register(client, "ret2@test.com")
    token = await login(client, "ret2@test.com")
    hub_id, _ = await _hub_with_indexed_page(
        client, testing_session, token, "Dim Hub", ["Old model chunk."], DeterministicFakeEmbedding(size=32)
    )

    async with testing_session() as session:
        user = await session.scalar(select(User).where(User.email == "ret2@test.com"))
        retriever = HubScopedRetriever(session=session, user=user, hub_scope=uuid.UUID(hub_id))
        with patch("course_work.services.rag.retriever.get_embedding", return_value=DeterministicFakeEmbedding(size=64)):
            assert await retriever._aget_relevant_documents("Old model chunk.") == []
        with patch("course_work.services.rag.retriever.get_embedding", return_value=DeterministicFakeEmbedding(size=32)):
            docs = await retriever._aget_relevant_documents("Old model chunk.")
            assert [d.page_content for d in docs] == ["Old model chunk."]


async def test_retriever_only_searches_hubs_the_user_can_access(client_and_session):
    from langchain_core.embeddings import DeterministicFakeEmbedding
    from course_work.models import User
    from course_work.services.rag.retriever import HubScopedRetriever

    client, testing_session = client_and_session
    await register(client, "owner@test.com")  # first user: global superadmin
    owner_token = await login(client, "owner@test.com")
    embedding = DeterministicFakeEmbedding(size=64)
    hub_id, _ = await _hub_with_indexed_page(client, testing_session, owner_token, "Private Hub", ["Secret."], embedding)

    # A plain user who is not a member of the hub.
    created = await client.post(
        "/users",
        headers=auth_header(owner_token),
        json={"email": "outsider@test.com", "password": "long-secure-password", "full_name": "Outsider"},
    )
    assert created.status_code == 201, created.text

    with patch("course_work.services.rag.retriever.get_embedding", return_value=embedding):
        async with testing_session() as session:
            outsider = await session.scalar(select(User).where(User.email == "outsider@test.com"))
            scoped = HubScopedRetriever(session=session, user=outsider, hub_scope=uuid.UUID(hub_id))
            assert await scoped._aget_relevant_documents("Secret.") == []
            unscoped = HubScopedRetriever(session=session, user=outsider)
            assert await unscoped._aget_relevant_documents("Secret.") == []

            owner = await session.scalar(select(User).where(User.email == "owner@test.com"))
            visible = HubScopedRetriever(session=session, user=owner)
            assert [d.page_content for d in await visible._aget_relevant_documents("Secret.")] == ["Secret."]
