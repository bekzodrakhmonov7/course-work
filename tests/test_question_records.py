"""Every question asked in a chat session leaves a question record: the organisation's own account of it, apart from
the asker's messages and never changed (GLOSSARY "Question record").

Questions are asked over HTTP with a fake answering model; there is no screen for the records yet, so they are read
from the database.
"""

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import delete, select

from course_work.deps import get_search_index
from course_work.models import ChatMessage, ChatSession, QuestionRecord
from tests.api import WikiClient, add_first_system_administrator, add_user, auth_header, login, run_the_worker
from tests.fakes import make_search_index
from tests.hubs import add_member, remove_member
from tests.test_chat import NAMING_EVERY_PASSAGE, add_indexed_page, ask, sse_events, sources_of, start_session

# A file the fake extractor reads as two passages: "%PDF-1.4" and "zebra stripes".
PDF = b"%PDF-1.4\n|zebra stripes"


async def records(client: WikiClient) -> list[QuestionRecord]:
    async with client.sessions() as db:
        return list(await db.scalars(select(QuestionRecord).order_by(QuestionRecord.asked_at)))


async def test_an_answered_question_leaves_one_record_of_who_asked_where_what_and_how_it_ended(client: WikiClient):
    asker = await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    session_id = await start_session(client, token, hub_id)

    resp = await ask(client, token, session_id, "What does the handbook say?")

    assert [e["type"] for e in sse_events(resp.text)] == ["token", "sources", "done"]
    [record] = await records(client)
    assert (record.asker_id, record.hub_id) == (UUID(asker["id"]), UUID(hub_id))
    assert (record.question, record.answer, record.model) == ("What does the handbook say?", "Answer", "local-answering")
    assert record.end == "answered"
    assert record.took_ms >= 0


async def test_what_was_found_is_kept_as_the_version_each_passage_came_from_with_its_distance_and_places(
    client: WikiClient,
):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    notes = "|".join(f"note {i}" for i in range(300))
    hub_id, page_id = await add_indexed_page(client, token, "Handbook", f"zebra crossing|{notes}")
    attachments_url = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    uploaded = await client.post(attachments_url, headers=auth_header(token), files={"file": ("z.pdf", PDF)})
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)
    [page_version] = (await client.get(f"/hubs/{hub_id}/pages/{page_id}/versions", headers=auth_header(token))).json()
    attachment_id = uploaded.json()["id"]
    [attachment_version] = (
        await client.get(f"{attachments_url}/{attachment_id}/versions", headers=auth_header(token))
    ).json()

    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
    resp = await ask(client, token, await start_session(client, token, hub_id), "zebra")

    sources = sources_of(sse_events(resp.text))
    [record] = await records(client)
    page, attachment = (page_version["id"], None), (None, attachment_version["id"])
    # Among 300 notes the two zebra passages lie too far by meaning to be among its best: found by words alone.
    assert [
        (s["content"], (p["page_version_id"], p["attachment_version_id"]), p["meaning_place"], p["word_place"])
        for s, p in zip(sources, record.found, strict=True)
    ] == [
        (sources[0]["content"], page, 1, None),
        ("zebra crossing", page, None, 1),
        (sources[2]["content"], page, 2, None),
        ("zebra stripes", attachment, None, 2),
        (sources[4]["content"], page, 3, None),
        (sources[5]["content"], page, 4, None),
        (sources[6]["content"], page, 5, None),
        (sources[7]["content"], page, 6, None),
    ]
    distances = [p["distance"] for p in record.found]
    assert distances[1] is None and distances[3] is None
    by_meaning = [d for d in distances if d is not None]
    assert by_meaning == sorted(by_meaning) and 0 < by_meaning[0] < 2
    # Where each came from, not what it said.
    kept = {"page_version_id", "attachment_version_id", "distance", "meaning_place", "word_place"}
    assert all(set(p) == kept for p in record.found)


async def test_a_question_whose_search_fails_ends_failed_and_the_asker_sees_the_same_error(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    session_id = await start_session(client, token, hub_id)

    class Unreachable:
        async def aembed_query(self, query):
            raise RuntimeError("503 the embedding model is unreachable")

    client.app.dependency_overrides[get_search_index] = lambda: make_search_index(
        client.sessions, embedding=Unreachable()
    )
    resp = await ask(client, token, session_id, "handbook text")

    assert sse_events(resp.text) == [{"type": "error", "content": "An internal error occurred. Please try again."}]
    [record] = await records(client)
    assert (record.end, record.question, record.found, record.answer, record.model) == (
        "failed",
        "handbook text",
        [],
        "",
        None,
    )


async def test_a_question_whose_model_fails_ends_failed_with_what_had_arrived(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    session_id = await start_session(client, token, hub_id)

    async def answer_then_fail(messages):
        yield type("Chunk", (), {"content": "The hand"})()
        raise RuntimeError("502 the model went away")

    client.providers.local.answering = SimpleNamespace(astream=answer_then_fail)
    resp = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "handbook text"}
    )

    assert [e["type"] for e in sse_events(resp.text)] == ["token", "error"]
    assert sse_events(resp.text)[-1]["content"] == "The AI provider returned an error. Please try again."
    [record] = await records(client)
    assert (record.end, record.answer, record.model, len(record.found)) == (
        "failed",
        "The hand",
        "local-answering",
        1,
    )


async def ask_and_leave(
    client: WikiClient, token: str, session_id: str, question: str, at: str = "token"
) -> list[dict]:
    """Ask, and leave as soon as an event of the type `at` arrives (by default the first part of the answer), as the
    browser does when the asker stops it or closes the page.

    Goes to the application itself: the test client reads every answer to its end. Returns the events that came.
    """
    arrived = asyncio.Event()
    requests = [{"type": "http.request", "body": json.dumps({"content": question}).encode(), "more_body": False}]

    async def receive():
        if requests:
            return requests.pop()
        await arrived.wait()
        return {"type": "http.disconnect"}

    body = b""

    async def send(message):
        nonlocal body
        body += message.get("body", b"")
        if f'"type": "{at}"'.encode() in body or f'"type":"{at}"'.encode() in body:
            arrived.set()

    path = f"/chat/sessions/{session_id}/messages"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"host", b"test"),
            (b"authorization", f"Bearer {token}".encode()),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("test", 80),
    }
    await client.app(scope, receive, send)
    return sse_events(body.decode())


async def test_a_question_the_asker_stops_ends_stopped_with_the_part_of_the_answer_that_had_arrived(
    client: WikiClient,
):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    session_id = await start_session(client, token, hub_id)

    async def answer_slowly(messages):
        yield type("Chunk", (), {"content": "The hand"})()
        await asyncio.Event().wait()  # the rest never comes before the asker leaves
        yield type("Chunk", (), {"content": "book says"})()

    client.providers.local.answering = SimpleNamespace(astream=answer_slowly)
    events = await asyncio.wait_for(ask_and_leave(client, token, session_id, "handbook text"), timeout=10)

    assert [e["type"] for e in events] == ["token"]
    [record] = await records(client)
    assert (record.end, record.answer, record.model, len(record.found)) == (
        "stopped",
        "The hand",
        "local-answering",
        1,
    )
    # The asker's own copy keeps no answer, as before.
    kept = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"]
    assert [m["role"] for m in kept] == ["user"]


async def test_deleting_the_chat_session_leaving_the_hub_and_deactivation_leave_the_record_as_it_was(
    client: WikiClient,
):
    await add_first_system_administrator(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    hub_id, _ = await add_indexed_page(client, admin_token, "Handbook", "handbook text")
    asker = await add_user(client, "asker@example.com")
    await add_member(client, admin_token, hub_id, asker["id"], "viewer")
    token = await login(client, "asker@example.com")
    session_id = await start_session(client, token, hub_id)
    assert (await ask(client, token, session_id, "handbook text")).status_code == 200

    def columns(record: QuestionRecord) -> dict:
        return {column.key: getattr(record, column.key) for column in QuestionRecord.__table__.columns}

    [before] = map(columns, await records(client))

    assert (await client.delete(f"/chat/sessions/{session_id}", headers=auth_header(token))).status_code == 204
    assert (await remove_member(client, admin_token, hub_id, asker["id"])).status_code == 204
    deactivated = await client.patch(
        f"/users/{asker['id']}", headers=auth_header(admin_token), json={"is_active": False}
    )
    assert deactivated.status_code == 200, deactivated.text

    assert list(map(columns, await records(client))) == [before]
    assert (before["asker_id"], before["end"]) == (UUID(asker["id"]), "answered")


async def stored(client: WikiClient, token: str, session_id: str) -> list[tuple[str, str]]:
    kept = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"]
    return [(m["role"], m["content"]) for m in kept]


@pytest.mark.parametrize("at", ["sources", "done"])
async def test_an_asker_who_leaves_after_the_whole_answer_keeps_it_and_the_record_ends_answered(
    client: WikiClient, at: str
):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    session_id = await start_session(client, token, hub_id)

    events = await asyncio.wait_for(ask_and_leave(client, token, session_id, "handbook text", at=at), timeout=10)

    assert at in [e["type"] for e in events]
    [record] = await records(client)
    assert (record.end, record.answer) == ("answered", "Answer")
    assert await stored(client, token, session_id) == [("user", "handbook text"), ("assistant", "Answer")]


async def test_an_asker_who_leaves_at_the_sentence_of_not_found_keeps_it_and_the_record_ends_not_found(
    client: WikiClient,
):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    session_id = await start_session(client, token, hub_id)
    client.providers.local.answering.answer = ["[[NOT FOUND: unrelated]]"]

    events = await asyncio.wait_for(ask_and_leave(client, token, session_id, "handbook text"), timeout=10)

    assert events[0]["type"] == "token"
    [record] = await records(client)
    assert (record.end, record.reason, record.answer) == ("not_found", "unrelated", events[0]["content"])
    assert await stored(client, token, session_id) == [("user", "handbook text"), ("assistant", events[0]["content"])]


async def test_an_answer_that_cannot_be_stored_is_kept_nowhere_the_asker_sees_an_error_and_the_record_ends_failed(
    client: WikiClient,
):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    session_id = await start_session(client, token, hub_id)

    async def answer_as_the_session_is_deleted(messages):
        # The chat session goes while the answer arrives: the answer has nowhere to be kept, and its commit fails.
        async with client.sessions() as db:
            await db.execute(delete(ChatSession).where(ChatSession.id == UUID(session_id)))
            await db.commit()
        yield type("Chunk", (), {"content": "Answer"})()

    client.providers.local.answering = SimpleNamespace(astream=answer_as_the_session_is_deleted)
    resp = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "handbook text"}
    )

    assert [e["type"] for e in sse_events(resp.text)] == ["token", "error"]
    assert sse_events(resp.text)[-1]["content"] == "An internal error occurred. Please try again."
    [record] = await records(client)
    assert (record.end, record.answer) == ("failed", "Answer")
    async with client.sessions() as db:
        assert list(await db.scalars(select(ChatMessage))) == []
