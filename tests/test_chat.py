import json

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from unittest.mock import AsyncMock, patch

import os
os.environ.setdefault("WIKI_JWT_SECRET_KEY", "a" * 64)

from course_work.database import Base
from course_work.deps import get_db, get_search_index
from course_work.main import create_app
from course_work.models import ChatMessage, ChatMessageRole, ChatSession
from tests.fakes import make_search_index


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

    # A real search index over the test database (fake Docling and embeddings):
    # a page created over HTTP is searchable by the time the request returns.
    search_index = make_search_index(testing_session)

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_search_index] = lambda: search_index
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


async def add_indexed_page(client: AsyncClient, token: str, title: str, text: str) -> tuple[str, str]:
    """Create a hub with one page; the page is in the search index when this returns."""
    hub_resp = await client.post("/hubs", headers=auth_header(token), json={"name": f"{title} hub"})
    assert hub_resp.status_code == 201, hub_resp.text
    hub_id = hub_resp.json()["id"]
    page_resp = await client.post(
        f"/hubs/{hub_id}/pages", headers=auth_header(token), json={"title": title, "content": text}
    )
    assert page_resp.status_code == 201, page_resp.text
    return hub_id, page_resp.json()["id"]


def sse_events(body: str) -> list[dict]:
    return [json.loads(line[len("data: "):]) for line in body.splitlines() if line.startswith("data: ")]


async def test_send_message_streams_response(client: AsyncClient):
    await register(client, "chat7@test.com")
    token = await login(client, "chat7@test.com")
    hub_id, page_id = await add_indexed_page(client, token, "Handbook", "Test context")

    # Scoped to the hub: across all hubs the starter page would be a source too.
    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={"hub_id": hub_id})
    session_id = create_resp.json()["id"]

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

    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["sources", "token", "token", "token", "done"]
    assert "".join(e["content"] for e in events if e["type"] == "token") == "Hello world"
    # The source is the page's passage, found in the real index and titled from the page.
    (source,) = events[0]["sources"]
    assert (source["content"], source["title"]) == ("Test context", "Handbook")
    assert (source["page_id"], source["hub_id"], source["source_type"]) == (page_id, hub_id, "page")


async def test_send_message_auto_titles_session(client: AsyncClient):
    await register(client, "chat8@test.com")
    token = await login(client, "chat8@test.com")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={})
    session_id = create_resp.json()["id"]
    assert create_resp.json()["title"] is None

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
    # A passage must be found so the flow reaches answer generation, where
    # get_llm() returns None → RuntimeError → error event.
    await add_indexed_page(client, token, "Notes", "Some context")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={})
    session_id = create_resp.json()["id"]

    with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
        mock_get_llm.return_value = None

        resp = await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(token), "Accept": "text/event-stream"},
            json={"content": "Hello?"},
        )
        assert resp.status_code == 200
        assert [e["type"] for e in sse_events(resp.text)] == ["sources", "error"]


async def test_send_message_only_searches_the_session_hub(client: AsyncClient):
    """A hub-scoped chat session draws sources from that hub alone."""
    await register(client, "chat-scope@test.com")
    token = await login(client, "chat-scope@test.com")
    hub_id, _ = await add_indexed_page(client, token, "Inside", "inside text")
    await add_indexed_page(client, token, "Outside", "outside text")

    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={"hub_id": hub_id})
    session_id = create_resp.json()["id"]

    with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
        mock_get_llm.return_value = None
        resp = await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(token), "Accept": "text/event-stream"},
            json={"content": "outside text"},
        )

    sources = sse_events(resp.text)[0]["sources"]
    assert [s["content"] for s in sources] == ["inside text"]


async def test_send_message_never_draws_on_hubs_the_user_cannot_read(client: AsyncClient):
    await register(client, "chat-owner@test.com")  # first user: global superadmin
    owner_token = await login(client, "chat-owner@test.com")
    hub_id, _ = await add_indexed_page(client, owner_token, "Private", "secret text")
    other = await create_user(client, owner_token, "chat-other@test.com")
    other_token = await login(client, "chat-other@test.com")

    async def sources_for(session_id: str) -> list[str]:
        with patch("course_work.services.rag.ai_retrieval.get_llm", return_value=None):
            resp = await client.post(
                f"/chat/sessions/{session_id}/messages",
                headers={**auth_header(other_token), "Accept": "text/event-stream"},
                json={"content": "secret text"},
            )
        return [s["content"] for s in sse_events(resp.text)[0]["sources"]]

    async def set_global_role(role: str) -> None:
        resp = await client.patch(f"/users/{other['id']}", headers=auth_header(owner_token), json={"role": role})
        assert resp.status_code == 200, resp.text

    # Not a member of any hub: a session across all hubs finds nothing.
    unscoped = (await client.post("/chat/sessions", headers=auth_header(other_token), json={})).json()["id"]
    assert await sources_for(unscoped) == []

    # As a global admin the hub is readable, with or without a hub-scoped session.
    await set_global_role("admin")
    scoped_resp = await client.post("/chat/sessions", headers=auth_header(other_token), json={"hub_id": hub_id})
    assert scoped_resp.status_code == 201, scoped_resp.text
    scoped = scoped_resp.json()["id"]
    assert await sources_for(scoped) == ["secret text"]
    # Across all hubs the starter page is readable as well; the nearest passage comes first.
    assert (await sources_for(unscoped))[0] == "secret text"

    # Access is checked at every question: once it is lost, the old session finds nothing.
    await set_global_role("user")
    assert await sources_for(scoped) == []
    assert await sources_for(unscoped) == []


async def test_send_message_no_results_returns_canned_message(client: AsyncClient):
    """State Machine: NO_RESULTS state — when no passages are found, return canned message without LLM."""
    await register(client, "chat10@test.com")
    token = await login(client, "chat10@test.com")

    hub_resp = await client.post("/hubs", headers=auth_header(token), json={"name": "Empty hub"})
    create_resp = await client.post(
        "/chat/sessions", headers=auth_header(token), json={"hub_id": hub_resp.json()["id"]}
    )
    session_id = create_resp.json()["id"]

    # The session's hub has no pages, so the search finds no passages.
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
