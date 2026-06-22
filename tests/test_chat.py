import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from unittest.mock import AsyncMock, patch

import os
os.environ.setdefault("WIKI_JWT_SECRET_KEY", "a" * 64)

from course_work.database import Base
from course_work.deps import get_db
from course_work.main import create_app
from course_work.models import ChatMessage, ChatMessageRole, ChatSession


@pytest.fixture
async def client():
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
        yield test_client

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


# ---------- Chat session CRUD tests ----------


async def test_create_chat_session(client: AsyncClient):
    await register(client, "chat1@test.com")
    token = await login(client, "chat1@test.com")

    resp = await client.post("/chat/sessions", headers=auth_header(token), json={"title": "My Session"})
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "My Session"
    assert data["user_id"] is not None


async def test_list_chat_sessions(client: AsyncClient):
    await register(client, "chat2@test.com")
    token = await login(client, "chat2@test.com")

    await client.post("/chat/sessions", headers=auth_header(token), json={"title": "Session A"})
    await client.post("/chat/sessions", headers=auth_header(token), json={"title": "Session B"})

    resp = await client.get("/chat/sessions", headers=auth_header(token))
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    titles = {s["title"] for s in data}
    assert titles == {"Session A", "Session B"}


async def test_get_chat_session_with_messages(client: AsyncClient):
    await register(client, "chat3@test.com")
    token = await login(client, "chat3@test.com")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={})
    session_id = create_resp.json()["id"]

    get_resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["id"] == session_id
    assert data["messages"] == []


async def test_delete_chat_session(client: AsyncClient):
    await register(client, "chat4@test.com")
    token = await login(client, "chat4@test.com")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={})
    session_id = create_resp.json()["id"]

    del_resp = await client.delete(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert del_resp.status_code == 204

    get_resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert get_resp.status_code == 404


async def test_chat_session_not_found(client: AsyncClient):
    await register(client, "chat5@test.com")
    token = await login(client, "chat5@test.com")

    resp = await client.get(f"/chat/sessions/12345678-1234-1234-1234-123456789abc", headers=auth_header(token))
    assert resp.status_code == 404


async def create_user(client: AsyncClient, token: str, email: str) -> dict:
    response = await client.post(
        "/users",
        headers=auth_header(token),
        json={"email": email, "password": "long-secure-password", "full_name": email.split("@")[0]},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_chat_session_unauthorized(client: AsyncClient):
    await register(client, "chat6a@test.com")
    token_a = await login(client, "chat6a@test.com")
    user_b = await create_user(client, token_a, "chat6b@test.com")
    token_b = await login(client, "chat6b@test.com")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token_a), json={})
    session_id = create_resp.json()["id"]

    resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token_b))
    assert resp.status_code == 404


# ---------- Chat message + SSE streaming tests ----------


async def test_send_message_streams_response(client: AsyncClient):
    await register(client, "chat7@test.com")
    token = await login(client, "chat7@test.com")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={})
    session_id = create_resp.json()["id"]

    # Mock retriever and LLM
    mock_doc = type("Doc", (), {
        "page_content": "Test context",
        "metadata": {
            "chunk_id": "12345678-1234-1234-1234-123456789abc",
            "page_id": "22345678-1234-1234-1234-123456789abc",
            "hub_id": "32345678-1234-1234-1234-123456789abc",
            "chunk_index": 0,
            "source_type": "page",
            "attachment_id": None,
        }
    })()

    with patch("course_work.services.rag.ai_retrieval.HubScopedRetriever") as MockRetriever:
        mock_retriever = AsyncMock()
        mock_retriever._aget_relevant_documents = AsyncMock(return_value=[mock_doc])
        MockRetriever.return_value = mock_retriever

        with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
            mock_llm = AsyncMock()
            async def mock_astream(msgs):
                for word in ["Hello", " ", "world"]:
                    yield type("Chunk", (), {"content": word})()
            mock_llm.astream = mock_astream
            mock_get_llm.return_value = mock_llm

            resp = await client.post(
                f"/chat/sessions/{session_id}/messages",
                headers={**auth_header(token), "Accept": "text/event-stream"},
                json={"content": "What is this?"},
            )
            assert resp.status_code == 200
            assert resp.headers["content-type"] == "text/event-stream; charset=utf-8"

            # Parse SSE events
            body = resp.text
            assert '"type"' in body
            assert 'sources' in body
            assert '"type"' in body and 'token' in body
            assert '"type"' in body and 'done' in body


async def test_send_message_auto_titles_session(client: AsyncClient):
    await register(client, "chat8@test.com")
    token = await login(client, "chat8@test.com")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={})
    session_id = create_resp.json()["id"]
    assert create_resp.json()["title"] is None

    with patch("course_work.services.rag.ai_retrieval.HubScopedRetriever") as MockRetriever:
        mock_retriever = AsyncMock()
        mock_retriever._aget_relevant_documents = AsyncMock(return_value=[])
        MockRetriever.return_value = mock_retriever

        with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
            mock_llm = AsyncMock()
            async def mock_astream(msgs):
                yield type("Chunk", (), {"content": "Hi"})()
            mock_llm.astream = mock_astream
            mock_get_llm.return_value = mock_llm

            await client.post(
                f"/chat/sessions/{session_id}/messages",
                headers={**auth_header(token), "Accept": "text/event-stream"},
                json={"content": "This is my first message"},
            )

    get_resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert get_resp.json()["title"] == "This is my first message"


async def test_send_message_no_llm_configured(client: AsyncClient):
    await register(client, "chat9@test.com")
    token = await login(client, "chat9@test.com")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={})
    session_id = create_resp.json()["id"]

    # Return a non-empty doc so the state machine reaches GENERATE_ANSWER,
    # where get_llm() returns None → RuntimeError → error event.
    mock_doc = type("Doc", (), {
        "page_content": "Some context",
        "metadata": {
            "chunk_id": "12345678-1234-1234-1234-123456789abc",
            "page_id": "22345678-1234-1234-1234-123456789abc",
            "hub_id": "32345678-1234-1234-1234-123456789abc",
            "chunk_index": 0,
            "source_type": "page",
            "attachment_id": None,
        }
    })()

    with patch("course_work.services.rag.ai_retrieval.HubScopedRetriever") as MockRetriever:
        mock_retriever = AsyncMock()
        mock_retriever._aget_relevant_documents = AsyncMock(return_value=[mock_doc])
        MockRetriever.return_value = mock_retriever

        with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
            mock_get_llm.return_value = None

            resp = await client.post(
                f"/chat/sessions/{session_id}/messages",
                headers={**auth_header(token), "Accept": "text/event-stream"},
                json={"content": "Hello?"},
            )
            assert resp.status_code == 200
            assert '"type"' in resp.text and 'error' in resp.text


async def test_send_message_no_results_returns_canned_message(client: AsyncClient):
    """State Machine: NO_RESULTS state — when no chunks found, return canned message without LLM."""
    await register(client, "chat10@test.com")
    token = await login(client, "chat10@test.com")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={})
    session_id = create_resp.json()["id"]

    # Retriever returns empty docs (no relevant context chunks found)
    with patch("course_work.services.rag.ai_retrieval.HubScopedRetriever") as MockRetriever:
        mock_retriever = AsyncMock()
        mock_retriever._aget_relevant_documents = AsyncMock(return_value=[])
        MockRetriever.return_value = mock_retriever

        # LLM should NOT be called — if it is, the test fails
        with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
            mock_get_llm.side_effect = AssertionError("LLM must not be called in NO_RESULTS state")

            resp = await client.post(
                f"/chat/sessions/{session_id}/messages",
                headers={**auth_header(token), "Accept": "text/event-stream"},
                json={"content": "What is the meaning of life?"},
            )
            assert resp.status_code == 200
            body = resp.text

            # SSE events: sources (empty) + token (canned message) + done
            assert 'sources' in body
            assert 'token' in body
            assert 'done' in body
            assert "couldn't find any relevant information" in body

    # Verify the canned message is persisted in chat history
    get_resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    messages = get_resp.json()["messages"]
    assistant_msgs = [m for m in messages if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert "couldn't find any relevant information" in assistant_msgs[0]["content"]
    assert assistant_msgs[0]["sources"] == []


async def test_create_chat_session_with_nonexistent_hub_returns_404(client: AsyncClient):
    """VULN-002: Creating a chat session with a non-existent hub_id should 404, not 500."""
    await register(client, "chat-vuln002a@test.com")
    token = await login(client, "chat-vuln002a@test.com")
    fake_hub_id = "00000000-0000-0000-0000-000000000000"
    resp = await client.post(
        "/chat/sessions",
        headers=auth_header(token),
        json={"title": "Test", "hub_id": fake_hub_id},
    )
    assert resp.status_code == 404


async def test_create_chat_session_with_inaccessible_hub_returns_403(client: AsyncClient):
    """VULN-002: Creating a chat session with a hub the user can't access should 403."""
    # User A creates a hub (first registered user is superadmin, can create hubs)
    await register(client, "chat-vuln002b-owner@test.com")
    owner_token = await login(client, "chat-vuln002b-owner@test.com")
    hub_resp = await client.post(
        "/hubs",
        headers=auth_header(owner_token),
        json={"name": "Private Hub"},
    )
    assert hub_resp.status_code == 201
    hub_id = hub_resp.json()["id"]

    # User B (regular user, no membership) tries to create a chat session scoped to that hub
    # Need to allow public registration or have admin create the user
    # First user is superadmin, so they can create users
    create_user_resp = await client.post(
        "/users",
        headers=auth_header(owner_token),
        json={"email": "chat-vuln002b-other@test.com", "password": "long-secure-password", "full_name": "Other"},
    )
    assert create_user_resp.status_code == 201
    other_token = await login(client, "chat-vuln002b-other@test.com")

    resp = await client.post(
        "/chat/sessions",
        headers=auth_header(other_token),
        json={"title": "Sneaky", "hub_id": hub_id},
    )
    assert resp.status_code == 403
