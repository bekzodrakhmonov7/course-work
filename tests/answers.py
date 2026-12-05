import json
import uuid
from contextlib import aclosing
from types import SimpleNamespace

from httpx import AsyncClient
from sqlalchemy import select

from course_work.database import act_for
from course_work.deps import get_search_index
from course_work.hub_access import HubAccess
from course_work.models import ChatMessage, ChatMessageRole, ChatSession, User
from course_work.services.rag.answering import (
    Done,
    Event,
    Failed,
    NotFound,
    Removed,
    Sentence,
    Unchecked,
    answer_question,
)
from tests.accounts import sessions_as
from tests.api import WikiClient, add_first_system_administrator, auth_header, login, run_the_worker
from tests.chat import NAMING_EVERY_PASSAGE, add_indexed_page, sse_events, start_session
from tests.hubs import HubOverHttp

NOT_FOUND_SENTENCE = 'I couldn\'t find an answer to this in the "Handbook hub" hub.'


async def ask_writing(client: WikiClient, token: str, session_id: str, question: str, chunks: list[str]):
    """Ask with an answering model, the hub's default, that writes `chunks`; return the events and what the model was
    given."""
    given = []

    async def write(messages):
        given.append(messages)
        for chunk in chunks:
            yield SimpleNamespace(content=chunk)

    client.providers.local.answering = SimpleNamespace(astream=write)
    resp = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": question}
    )
    assert resp.status_code == 200, resp.text
    return sse_events(resp.text), given


async def answered(
    client: WikiClient, session_id: str, question: str, *, asker: str = "asker@example.com", search_index=None, until=None
) -> list[Event]:
    """Ask `question` in the chat session `session_id` of `asker` straight of the module that answers it, as the API
    does once it took the question, on the API's database account; its events. With `until` (an event type) the
    asker leaves as soon as such an event arrives."""
    async with sessions_as(client.sessions, "api")() as session:
        user = await session.scalar(select(User).where(User.email == asker))
        await act_for(session, user.id)
        chat_session = await session.get(ChatSession, uuid.UUID(session_id))
        message = ChatMessage(session_id=chat_session.id, role=ChatMessageRole.user, content=question)
        session.add(message)
        await session.commit()
        model_giver = client.providers.model_giver
        events = []
        answer = answer_question(
            session,
            chat_session,
            message,
            search_index=search_index or client.app.dependency_overrides[get_search_index](),
            model_giver=model_giver,
            hub_access=HubAccess(session, None, user, model_giver),
            asked_at=client.clock(),
        )
        async with aclosing(answer):
            async for event in answer:
                events.append(event)
                if until is not None and isinstance(event, until):
                    break
        return events


def writes(client: WikiClient, *chunks) -> list:
    """The hub's answering model writes `chunks`, awaiting any that is a coroutine function; what it was given."""
    given = []

    async def write(messages):
        given.append(messages)
        for chunk in chunks:
            if callable(chunk):
                await chunk()
            else:
                yield SimpleNamespace(content=chunk)

    client.providers.local.answering = SimpleNamespace(astream=write)
    return given


async def answered_writing(client: WikiClient, session_id: str, question: str, chunks: list[str]):
    """`answered`, with an answering model that writes `chunks`; the events and what the model was given. The hub's
    answering model is back in place afterwards, for the content scan of a page edited later."""
    model = client.providers.local.answering
    given = writes(client, *chunks)
    try:
        return await answered(client, session_id, question), given
    finally:
        client.providers.local.answering = model


_KINDS = {Sentence: "sentence", Removed: "removed", Unchecked: "unchecked", NotFound: "not_found", Done: "done"}


def told(events: list[Event]) -> list[tuple[str, str | None]]:
    """Each event as (its kind, its text): a sentence's or "not found"'s content, a failure's note ("failed"), and
    None for the others."""
    return [
        ("failed", e.note) if isinstance(e, Failed) else (_KINDS[type(e)], getattr(e, "content", None)) for e in events
    ]


async def handbook(client: WikiClient) -> tuple[str, str, str]:
    """A hub "Handbook" with one indexed page, and a chat session in it; returns (token, hub id, session id)."""
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    return token, hub_id, await start_session(client, token, hub_id)


async def stored_messages(client: WikiClient, token: str, session_id: str) -> list[tuple[str, str, list | None]]:
    session = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()
    return [(m["role"], m["content"], m["sources"]) for m in session["messages"]]


BELOW = 0.1


def below_the_relevance_limit(client: WikiClient):
    """As a reranking model that scores every sentence of the hub below the relevance limit."""
    client.providers.reranking.otherwise = BELOW


async def ask_writing_keeping_the_model(client: WikiClient, token: str, session_id: str, question: str, chunks: list[str]):
    """Ask with an answering model that writes `chunks`; the events and what the model was given. The hub's answering
    model is back in place afterwards, for the content scan of a page edited later."""
    answering = client.providers.local.answering
    try:
        return await ask_writing(client, token, session_id, question, chunks)
    finally:
        client.providers.local.answering = answering


HANDBOOK = "The office opens at nine. Parking is free for staff. Lunch is at noon."


async def handbook_with_page(client: WikiClient, text: str = HANDBOOK) -> tuple[str, str, str, str]:
    """A hub "Handbook hub" with one indexed page of `text`, and a chat session in it; (token, hub, page, session)."""
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Handbook", text)
    return token, hub_id, page_id, await start_session(client, token, hub_id)


def ranked(client: WikiClient, *best_first: str) -> None:
    """The reranking model scores `best_first` in that order above every other sentence."""
    client.providers.reranking.table = {text: 1.0 - i / 100 for i, text in enumerate(best_first)}
    client.providers.reranking.otherwise = 0.1


def shown(events: list[dict]) -> list[tuple]:
    """Each event as the asker reads it: a sentence with its quote numbers and its quotes' (number, text); a removed
    sentence with its quotes' alone."""
    out = []
    for e in events:
        if e["type"] == "sentence":
            out.append(("sentence", e["content"], e["quote_numbers"], [(q["number"], q["content"]) for q in e["quotes"]]))
        elif e["type"] in ("removed", "unchecked"):
            out.append((e["type"], [(q["number"], q["content"]) for q in e["quotes"]]))
        else:
            out.append((e["type"], e.get("content")))
    return out


async def session_of(client: WikiClient, token: str, session_id: str) -> dict:
    return (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()


async def ask_and_capture_prompt(client: AsyncClient, token: str, session_id: str, question: str):
    """Ask with an answering model that names every passage; return the response and the system prompt it was given."""
    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
    response = await client.post(
        f"/chat/sessions/{session_id}/messages",
        headers={**auth_header(token), "Accept": "text/event-stream"},
        json={"content": question},
    )
    assert response.status_code == 200, response.text
    # The system message, then the question of a new chat session.
    prompt, _ = client.providers.local.answering.received
    return response, prompt


def context_block(prompt: str) -> str:
    """What lies between the context block's opening tag and the first closing tag after it."""
    start = prompt.rindex("<context>") + len("<context>")
    return prompt[start : prompt.index("</context>", start)]


async def hub_with_one_passage(client: AsyncClient, email: str, text: str) -> tuple[str, str, str]:
    """A hub whose one passage is `text`: an empty page with a text file attached.

    A file, since its text is a passage as the editor wrote it, where a page's
    HTML is sanitized first. Text the content scan holds is approved by the hub's
    hub administrator: the prompt's block is the line behind the scan.
    """
    await add_first_system_administrator(client, email)
    token = await login(client, email)
    hub_id, page_id = await add_indexed_page(client, token, "Handbook", "")
    uploaded = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files={"file": ("handbook.txt", text.encode(), "text/plain")},
    )
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)
    held = await client.get(f"/hubs/{hub_id}/needs-attention", headers=auth_header(token))
    for entry in held.json():
        approved = await client.post(
            f"/hubs/{hub_id}/needs-attention/{entry['version_id']}/approve", headers=auth_header(token)
        )
        assert approved.status_code == 204, approved.text
    await run_the_worker(client)
    return token, hub_id, await start_session(client, token, hub_id)


async def ask_in_hub(client: WikiClient, hub: HubOverHttp, question: str) -> list[dict]:
    """Ask in a new chat session of the hub's viewer; the events of the answer."""
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    assert started.status_code == 201, started.text
    answered = await client.post(
        f"/chat/sessions/{started.json()['id']}/messages", headers=hub.viewer, json={"content": question}
    )
    assert answered.status_code == 200, answered.text
    return [json.loads(line[len("data: "):]) for line in answered.text.splitlines() if line.startswith("data: ")]
