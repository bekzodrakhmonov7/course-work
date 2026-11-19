import json
import re

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from unittest.mock import AsyncMock, patch
from uuid import UUID

from course_work.deps import get_search_index
from course_work.models import ChatMessage, ChatMessageRole, ChatSession
from tests.api import add_first_system_administrator, add_user, auth_header, login, run_the_worker
from tests.fakes import make_search_index
from tests.hubs import add_member, create_hub, remove_member


async def starter_hub_id(client: AsyncClient, token: str) -> str:
    """The hub the first registered user is a member of from the start."""
    return (await client.get("/hubs", headers=auth_header(token))).json()[0]["id"]


async def start_session(client: AsyncClient, token: str, hub_id: str, title: str | None = None) -> str:
    response = await client.post(
        "/chat/sessions", headers=auth_header(token), json={"hub_id": hub_id, "title": title}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


# ---------- Chat session CRUD tests ----------


async def test_create_chat_session(client: AsyncClient):
    await add_first_system_administrator(client, "chat1@test.com")
    token = await login(client, "chat1@test.com")

    hub_id = await starter_hub_id(client, token)

    resp = await client.post(
        "/chat/sessions", headers=auth_header(token), json={"title": "My Session", "hub_id": hub_id}
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "My Session"
    assert data["user_id"] is not None
    assert data["hub_id"] == hub_id


async def test_starting_a_chat_session_without_a_hub_is_rejected(client: AsyncClient):
    await add_first_system_administrator(client, "chat-nohub@test.com")
    token = await login(client, "chat-nohub@test.com")

    for payload in ({}, {"title": "No hub"}, {"hub_id": None}):
        resp = await client.post("/chat/sessions", headers=auth_header(token), json=payload)
        assert resp.status_code == 422, resp.text

    # Nor is there a list of sessions outside a hub.
    resp = await client.get("/chat/sessions", headers=auth_header(token))
    assert resp.status_code == 422, resp.text


async def test_list_chat_sessions(client: AsyncClient):
    await add_first_system_administrator(client, "chat2@test.com")
    token = await login(client, "chat2@test.com")

    hub_id = await starter_hub_id(client, token)
    other_hub_id = (await create_hub(client, token, "Other hub"))["id"]

    await start_session(client, token, hub_id, "Session A")
    await start_session(client, token, hub_id, "Session B")
    await start_session(client, token, other_hub_id, "Elsewhere")

    resp = await client.get("/chat/sessions", headers=auth_header(token), params={"hub_id": hub_id})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    titles = {s["title"] for s in data}
    assert titles == {"Session A", "Session B"}


async def test_get_chat_session_with_messages(client: AsyncClient):
    await add_first_system_administrator(client, "chat3@test.com")
    token = await login(client, "chat3@test.com")

    session_id = await start_session(client, token, await starter_hub_id(client, token))

    get_resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["id"] == session_id
    assert data["messages"] == []


async def test_delete_chat_session(client: AsyncClient):
    await add_first_system_administrator(client, "chat4@test.com")
    token = await login(client, "chat4@test.com")

    session_id = await start_session(client, token, await starter_hub_id(client, token))

    del_resp = await client.delete(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert del_resp.status_code == 204

    get_resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert get_resp.status_code == 404


async def test_chat_session_not_found(client: AsyncClient):
    await add_first_system_administrator(client, "chat5@test.com")
    token = await login(client, "chat5@test.com")

    resp = await client.get(f"/chat/sessions/12345678-1234-1234-1234-123456789abc", headers=auth_header(token))
    assert resp.status_code == 404


async def test_chat_session_unauthorized(client: AsyncClient):
    await add_first_system_administrator(client, "chat6a@test.com")
    token_a = await login(client, "chat6a@test.com")
    user_b = await add_user(client, "chat6b@test.com")
    token_b = await login(client, "chat6b@test.com")

    hub_id = await starter_hub_id(client, token_a)
    await add_member(client, token_a, hub_id, user_b["id"], "viewer")
    session_id = await start_session(client, token_a, hub_id)

    # A session is its owner's alone, even among members of the same hub.
    resp = await client.get("/chat/sessions", headers=auth_header(token_b), params={"hub_id": hub_id})
    assert resp.json() == []

    resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token_b))
    assert resp.status_code == 404


# ---------- Chat message + SSE streaming tests ----------


async def add_indexed_page(client: AsyncClient, token: str, title: str, text: str) -> tuple[str, str]:
    """Create a hub with one page; the page is in the search index when this returns."""
    hub_id = (await create_hub(client, token, f"{title} hub"))["id"]
    page_resp = await client.post(
        f"/hubs/{hub_id}/pages", headers=auth_header(token), json={"title": title, "content": text}
    )
    assert page_resp.status_code == 201, page_resp.text
    await run_the_worker(client)
    return hub_id, page_resp.json()["id"]


def sse_events(body: str) -> list[dict]:
    return [json.loads(line[len("data: "):]) for line in body.splitlines() if line.startswith("data: ")]


async def test_send_message_streams_response(client: AsyncClient):
    await add_first_system_administrator(client, "chat7@test.com")
    token = await login(client, "chat7@test.com")
    hub_id, page_id = await add_indexed_page(client, token, "Handbook", "Test context")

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
    await add_first_system_administrator(client, "chat8@test.com")
    token = await login(client, "chat8@test.com")

    session_id = await start_session(client, token, await starter_hub_id(client, token))

    await client.post(
        f"/chat/sessions/{session_id}/messages",
        headers={**auth_header(token), "Accept": "text/event-stream"},
        json={"content": "This is my first message"},
    )

    get_resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert get_resp.json()["title"] == "This is my first message"


async def test_send_message_no_llm_configured(client: AsyncClient):
    await add_first_system_administrator(client, "chat9@test.com")
    token = await login(client, "chat9@test.com")
    # A passage must be found so the flow reaches answer generation, where
    # get_llm() returns None → RuntimeError → error event.
    hub_id, _ = await add_indexed_page(client, token, "Notes", "Some context")
    session_id = await start_session(client, token, hub_id)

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
    """An answer in one hub never cites a passage of another hub the asker is also a member of."""
    await add_first_system_administrator(client, "chat-scope@test.com")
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
    await add_first_system_administrator(client, "chat-owner@test.com")  # first user: system administrator
    owner_token = await login(client, "chat-owner@test.com")
    hub_id, _ = await add_indexed_page(client, owner_token, "Private", "secret text")
    other = await add_user(client, "chat-other@test.com")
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

    # Becoming a system administrator changes nothing: no chat session in the hub.
    await set_global_role("admin")
    scoped_resp = await client.post("/chat/sessions", headers=auth_header(other_token), json={"hub_id": hub_id})
    assert scoped_resp.status_code == 403, scoped_resp.text

    # Membership is what opens the hub, to a viewer as well.
    await add_member(client, owner_token, hub_id, other["id"], "viewer")
    assert await sources_for(await start_session(client, other_token, hub_id)) == ["secret text"]


async def ask(client: AsyncClient, token: str, session_id: str, question: str):
    """Ask in a session with an assistant that answers "Answer"; return the response."""
    with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
        mock_llm = AsyncMock()

        async def mock_astream(msgs):
            yield type("Chunk", (), {"content": "Answer"})()

        mock_llm.astream = mock_astream
        mock_get_llm.return_value = mock_llm
        return await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(token), "Accept": "text/event-stream"},
            json={"content": question},
        )


async def test_a_system_administrator_who_is_a_viewer_asks_a_question_in_the_hub_and_gets_an_answer(
    client: AsyncClient,
):
    await add_first_system_administrator(client, "chat-sysadmin-owner@test.com")
    owner_token = await login(client, "chat-sysadmin-owner@test.com")
    hub_id, _ = await add_indexed_page(client, owner_token, "Handbook", "handbook text")
    viewer = await add_user(client, "chat-sysadmin-viewer@test.com")
    promoted = await client.patch(f"/users/{viewer['id']}", headers=auth_header(owner_token), json={"role": "admin"})
    assert promoted.status_code == 200, promoted.text
    await add_member(client, owner_token, hub_id, viewer["id"], "viewer")
    viewer_token = await login(client, "chat-sysadmin-viewer@test.com")

    session_id = await start_session(client, viewer_token, hub_id)
    resp = await ask(client, viewer_token, session_id, "handbook text")

    assert resp.status_code == 200, resp.text
    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["sources", "token", "done"]
    assert [s["content"] for s in events[0]["sources"]] == ["handbook text"]
    assert events[1]["content"] == "Answer"


@pytest.mark.parametrize("hub_role", ["viewer", "editor", "admin"])
async def test_a_member_of_any_hub_role_starts_a_session_and_gets_an_answer(client: AsyncClient, hub_role: str):
    await add_first_system_administrator(client, "chat-roles-owner@test.com")
    owner_token = await login(client, "chat-roles-owner@test.com")
    hub_id, _ = await add_indexed_page(client, owner_token, "Handbook", "handbook text")
    member = await add_user(client, "chat-roles-member@test.com")
    member_token = await login(client, "chat-roles-member@test.com")
    await add_member(client, owner_token, hub_id, member["id"], hub_role)

    session_id = await start_session(client, member_token, hub_id)
    resp = await ask(client, member_token, session_id, "handbook text")

    assert resp.status_code == 200, resp.text
    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["sources", "token", "done"]
    assert [s["content"] for s in events[0]["sources"]] == ["handbook text"]
    assert events[1]["content"] == "Answer"


async def test_a_chat_session_follows_its_owners_membership_of_the_hub(client: AsyncClient):
    await add_first_system_administrator(client, "chat-follow-owner@test.com")
    owner_token = await login(client, "chat-follow-owner@test.com")
    hub_id, _ = await add_indexed_page(client, owner_token, "Handbook", "handbook text")
    member = await add_user(client, "chat-follow-member@test.com")
    token = await login(client, "chat-follow-member@test.com")
    await add_member(client, owner_token, hub_id, member["id"], "viewer")

    session_id = await start_session(client, token, hub_id, "Kept")
    assert (await ask(client, token, session_id, "handbook text")).status_code == 200

    async def listed() -> list[str]:
        resp = await client.get("/chat/sessions", headers=auth_header(token), params={"hub_id": hub_id})
        assert resp.status_code == 200, resp.text
        return [s["id"] for s in resp.json()]

    async def messages() -> list[tuple[str, str]]:
        resp = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
        assert resp.status_code == 200, resp.text
        return [(m["role"], m["content"]) for m in resp.json()["messages"]]

    before = [("user", "handbook text"), ("assistant", "Answer")]
    assert await listed() == [session_id]
    assert await messages() == before

    assert (await remove_member(client, owner_token, hub_id, member["id"])).status_code == 204

    assert await listed() == []
    assert (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).status_code == 404
    assert (await ask(client, token, session_id, "asked from outside")).status_code == 404
    assert (await client.delete(f"/chat/sessions/{session_id}", headers=auth_header(token))).status_code == 404

    # Nothing was deleted and the refused question stored nothing: it all returns with the membership.
    await add_member(client, owner_token, hub_id, member["id"], "viewer")
    assert await listed() == [session_id]
    assert await messages() == before
    assert (await ask(client, token, session_id, "back again")).status_code == 200
    assert await messages() == before + [("user", "back again"), ("assistant", "Answer")]


async def test_the_database_refuses_a_chat_session_without_a_hub(client: AsyncClient, sessions):
    user = await add_first_system_administrator(client, "chat-db@test.com")

    async with sessions() as db:
        db.add(ChatSession(user_id=UUID(user["id"]), hub_id=None))
        with pytest.raises(IntegrityError):
            await db.commit()


async def test_send_message_no_results_returns_canned_message(client: AsyncClient):
    """State Machine: NO_RESULTS state — when no passages are found, return canned message without LLM."""
    await add_first_system_administrator(client, "chat10@test.com")
    token = await login(client, "chat10@test.com")

    hub = await create_hub(client, token, "Empty hub")
    create_resp = await client.post("/chat/sessions", headers=auth_header(token), json={"hub_id": hub["id"]})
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


async def test_an_answer_in_a_hub_of_more_than_eight_passages_comes_from_the_eight_best_first(client: AsyncClient):
    await add_first_system_administrator(client, "chat-eight@test.com")
    token = await login(client, "chat-eight@test.com")
    hub_id, _ = await add_indexed_page(client, token, "Notes", "|".join(f"note {i}" for i in range(12)))
    session_id = await start_session(client, token, hub_id)
    question = "note 7"
    best_first = [p.text for p in await client.search_index.search(question, [UUID(hub_id)])]
    prompts = []

    with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
        mock_llm = AsyncMock()

        async def mock_astream(msgs):
            prompts.append(msgs[0].content)
            yield type("Chunk", (), {"content": "Answer"})()

        mock_llm.astream = mock_astream
        mock_get_llm.return_value = mock_llm
        resp = await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(token), "Accept": "text/event-stream"},
            json={"content": question},
        )

    assert len(best_first) == 8 and best_first[0] == "note 7"
    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["sources", "token", "done"]
    assert [s["content"] for s in events[0]["sources"]] == best_first
    (prompt,) = prompts
    numbered = re.findall(r'<source id="(\d+)">\n(.*?)\n</source>', prompt, flags=re.DOTALL)
    assert numbered == [(str(i), text) for i, text in enumerate(best_first, 1)]
    kept = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"]
    assert [s["content"] for s in kept[-1]["sources"]] == best_first


async def test_a_failing_embedding_model_ends_the_question_with_an_error_and_keeps_no_answer(client: AsyncClient):
    await add_first_system_administrator(client, "chat-embedding-down@test.com")
    token = await login(client, "chat-embedding-down@test.com")
    hub_id, _ = await add_indexed_page(client, token, "Notes", "note one|note two")
    session_id = await start_session(client, token, hub_id)

    class Unreachable:
        async def aembed_query(self, query):
            raise RuntimeError("503 the embedding model is unreachable")

    client.app.dependency_overrides[get_search_index] = lambda: make_search_index(
        client.sessions, embedding=Unreachable()
    )
    with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
        mock_get_llm.side_effect = AssertionError("no answer is built from word search alone")
        resp = await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(token), "Accept": "text/event-stream"},
            json={"content": "note one"},
        )

    assert [e["type"] for e in sse_events(resp.text)] == ["error"]
    kept = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"]
    assert [m["role"] for m in kept] == ["user"]


async def test_create_chat_session_with_nonexistent_hub_returns_404(client: AsyncClient):
    """VULN-002: Creating a chat session with a non-existent hub_id should 404, not 500."""
    await add_first_system_administrator(client, "chat-vuln002a@test.com")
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
    # User A creates a hub (the first user is a system administrator, can create hubs)
    await add_first_system_administrator(client, "chat-vuln002b-owner@test.com")
    owner_token = await login(client, "chat-vuln002b-owner@test.com")
    hub_id = (await create_hub(client, owner_token, "Private Hub"))["id"]

    # User B (regular user, no membership) tries to create a chat session scoped to that hub
    await add_user(client, "chat-vuln002b-other@test.com")
    other_token = await login(client, "chat-vuln002b-other@test.com")

    resp = await client.post(
        "/chat/sessions",
        headers=auth_header(other_token),
        json={"title": "Sneaky", "hub_id": hub_id},
    )
    assert resp.status_code == 403
