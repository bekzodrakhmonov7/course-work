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


def test_pad_vector():
    from course_work.services.rag.indexer import _pad_vector
    from course_work.models import MAX_EMBEDDING_DIM

    short = [1.0, 2.0, 3.0]
    padded = _pad_vector(short)
    assert len(padded) == MAX_EMBEDDING_DIM
    assert padded[:3] == [1.0, 2.0, 3.0]
    assert all(v == 0.0 for v in padded[3:])

    exact = [float(i) for i in range(MAX_EMBEDDING_DIM)]
    padded_exact = _pad_vector(exact)
    assert len(padded_exact) == MAX_EMBEDDING_DIM
    assert padded_exact == exact

    long = [float(i) for i in range(MAX_EMBEDDING_DIM + 10)]
    padded_long = _pad_vector(long)
    assert len(padded_long) == MAX_EMBEDDING_DIM
    assert padded_long == exact


def test_pad_vector_numpy_array():
    """_pad_vector must accept numpy arrays (converts via .tolist())."""
    import numpy as np
    from course_work.services.rag.indexer import _pad_vector
    from course_work.models import MAX_EMBEDDING_DIM

    arr = np.array([1.0, 2.0, 3.0])
    padded = _pad_vector(arr)
    assert len(padded) == MAX_EMBEDDING_DIM
    assert padded[:3] == [1.0, 2.0, 3.0]
    assert all(v == 0.0 for v in padded[3:])
    assert isinstance(padded, list)


def test_pad_vector_string_json():
    """_pad_vector must accept a JSON string representation."""
    from course_work.services.rag.indexer import _pad_vector
    from course_work.models import MAX_EMBEDDING_DIM

    padded = _pad_vector("[1.0, 2.0, 3.0]")
    assert len(padded) == MAX_EMBEDDING_DIM
    assert padded[:3] == [1.0, 2.0, 3.0]


def test_pad_vector_none():
    """_pad_vector must accept None (returns all zeros)."""
    from course_work.services.rag.indexer import _pad_vector
    from course_work.models import MAX_EMBEDDING_DIM

    padded = _pad_vector(None)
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
