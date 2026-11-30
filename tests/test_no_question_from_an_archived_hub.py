"""No question is answered from an archived hub; the chat sessions already there stay with their owner."""

import json

from httpx import AsyncClient
from sqlalchemy import select

from course_work.models import QuestionRecord

from tests.api import add_first_system_administrator, add_user, auth_header, login
from tests.hubs import add_member
from tests.test_archiving_hubs import archive, bring_back
from tests.test_chat import NAMING_EVERY_PASSAGE, add_indexed_page, ask, sse_events, sources_of, start_session


async def _hub_with_a_handbook_and_a_viewer(client: AsyncClient) -> dict:
    """A hub whose page "Handbook" is in the search index, its creator a system administrator, and a viewer."""
    await add_first_system_administrator(client, "creator@example.com")
    token = await login(client, "creator@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    member = await add_user(client, "member@example.com")
    await add_member(client, token, hub_id, member["id"], "viewer")
    return {"hub_id": hub_id, "token": token, "member_token": await login(client, "member@example.com")}


async def test_a_chat_session_is_not_started_in_an_archived_hub(client: AsyncClient):
    ctx = await _hub_with_a_handbook_and_a_viewer(client)
    hub_id = ctx["hub_id"]
    assert (await archive(client, ctx["token"], hub_id)).status_code == 200

    for token in (ctx["member_token"], ctx["token"]):
        refused = await client.post("/chat/sessions", headers=auth_header(token), json={"hub_id": hub_id})
        assert refused.status_code == 403, refused.text
        assert refused.json()["detail"] == "Hub is archived"
        listed = await client.get("/chat/sessions", headers=auth_header(token), params={"hub_id": hub_id})
        assert listed.json() == []


async def test_a_question_is_not_asked_in_a_chat_session_of_an_archived_hub_and_is_not_kept(client: AsyncClient):
    ctx = await _hub_with_a_handbook_and_a_viewer(client)
    hub_id, member_token = ctx["hub_id"], ctx["member_token"]
    session_id = await start_session(client, member_token, hub_id)
    assert (await archive(client, ctx["token"], hub_id)).status_code == 200

    refused = await ask(client, member_token, session_id, "handbook text")

    assert refused.status_code == 403, refused.text
    assert refused.json()["detail"] == "Hub is archived"
    # No passage of the hub was shown, and neither the question nor a title from it was recorded.
    kept = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(member_token))
    assert kept.status_code == 200, kept.text
    assert (kept.json()["title"], kept.json()["messages"]) == (None, [])


async def test_the_owner_lists_reads_and_deletes_their_chat_sessions_of_an_archived_hub(client: AsyncClient):
    ctx = await _hub_with_a_handbook_and_a_viewer(client)
    hub_id, headers = ctx["hub_id"], auth_header(ctx["member_token"])
    answered_id = await start_session(client, ctx["member_token"], hub_id)
    assert (await ask(client, ctx["member_token"], answered_id, "handbook text")).status_code == 200
    other_id = await start_session(client, ctx["member_token"], hub_id, "Other")
    assert (await archive(client, ctx["token"], hub_id)).status_code == 200

    listed = await client.get("/chat/sessions", headers=headers, params={"hub_id": hub_id})
    assert listed.status_code == 200, listed.text
    assert {s["id"]: s["title"] for s in listed.json()} == {answered_id: "handbook text", other_id: "Other"}

    read = await client.get(f"/chat/sessions/{answered_id}", headers=headers)
    assert read.status_code == 200, read.text
    assert [(m["role"], m["content"]) for m in read.json()["messages"]] == [
        ("user", "handbook text"),
        ("assistant", "Answer."),
    ]

    assert (await client.delete(f"/chat/sessions/{other_id}", headers=headers)).status_code == 204
    listed = await client.get("/chat/sessions", headers=headers, params={"hub_id": hub_id})
    assert [s["id"] for s in listed.json()] == [answered_id]


async def test_an_answer_that_is_arriving_when_the_hub_is_archived_gets_no_further_part_and_is_not_kept(
    client: AsyncClient,
):
    ctx = await _hub_with_a_handbook_and_a_viewer(client)
    hub_id, token, member_token = ctx["hub_id"], ctx["token"], ctx["member_token"]
    session_id = await start_session(client, member_token, hub_id)

    async def archiving():
        assert (await archive(client, token, hub_id)).status_code == 200

    client.providers.local.answering.answer = ["First [1]. Sec", archiving, "ond [1].", " Third [1]."]
    resp = await client.post(
        f"/chat/sessions/{session_id}/messages",
        headers={**auth_header(member_token), "Accept": "text/event-stream"},
        json={"content": "handbook text"},
    )

    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["sentence", "error"]
    assert events[0]["content"] == "First."
    assert events[1]["content"] == "You no longer have access to this hub"
    kept = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(member_token))
    assert [(m["role"], m["content"]) for m in kept.json()["messages"]] == [("user", "handbook text")]


async def test_an_answer_whose_last_part_arrived_as_the_hub_was_archived_is_not_kept(client: AsyncClient):
    ctx = await _hub_with_a_handbook_and_a_viewer(client)
    hub_id, token, member_token = ctx["hub_id"], ctx["token"], ctx["member_token"]
    session_id = await start_session(client, member_token, hub_id)

    async def archiving():
        assert (await archive(client, token, hub_id)).status_code == 200

    client.providers.local.answering.answer = ["Whole [1]. Last", archiving]
    resp = await client.post(
        f"/chat/sessions/{session_id}/messages",
        headers={**auth_header(member_token), "Accept": "text/event-stream"},
        json={"content": "handbook text"},
    )

    assert [e["type"] for e in sse_events(resp.text)] == ["sentence", "error"]
    kept = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(member_token))
    assert [(m["role"], m["content"]) for m in kept.json()["messages"]] == [("user", "handbook text")]


async def test_after_the_hub_is_brought_back_a_question_in_an_old_chat_session_is_answered_from_its_content(
    client: AsyncClient,
):
    ctx = await _hub_with_a_handbook_and_a_viewer(client)
    hub_id, token, member_token = ctx["hub_id"], ctx["token"], ctx["member_token"]
    session_id = await start_session(client, member_token, hub_id)
    assert (await archive(client, token, hub_id)).status_code == 200
    assert (await ask(client, member_token, session_id, "handbook text")).status_code == 403
    assert (await bring_back(client, token, hub_id)).status_code == 200

    client.providers.local.answering.answer = ["Answer [1]"]
    resp = await ask(client, member_token, session_id, "handbook text")

    assert resp.status_code == 200, resp.text
    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["sentence", "done"]
    assert [s["content"] for s in sources_of(events)] == ["handbook text"]
    # And a new chat session is started there again.
    await start_session(client, member_token, hub_id)


async def test_a_question_in_another_hub_of_the_member_draws_nothing_from_the_archived_one(client: AsyncClient):
    ctx = await _hub_with_a_handbook_and_a_viewer(client)
    token = ctx["token"]
    other_hub_id, _ = await add_indexed_page(client, token, "Manual", "handbook text of the manual")
    assert (await archive(client, token, ctx["hub_id"])).status_code == 200

    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
    resp = await ask(client, token, await start_session(client, token, other_hub_id), "handbook text")

    (source,) = sources_of(sse_events(resp.text))
    assert (source["hub_id"], source["title"]) == (other_hub_id, "Manual")


async def test_a_hub_archived_after_the_question_was_let_in_gives_it_no_passage_to_use_show_or_record(
    client: AsyncClient,
):
    """The hub is archived after the asker's access was checked, while the question is embedded: the search itself
    leaves the archived hub out (FR-10), so nothing of it reaches the model, the asker or the question record."""
    ctx = await _hub_with_a_handbook_and_a_viewer(client)
    hub_id, token, member_token = ctx["hub_id"], ctx["token"], ctx["member_token"]
    session_id = await start_session(client, member_token, hub_id)

    async def archiving():
        assert (await archive(client, token, hub_id)).status_code == 200

    client.providers.local.embedding.while_embedding_a_question = archiving
    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
    resp = await ask(client, member_token, session_id, "handbook text")

    events = sse_events(resp.text)
    # The answer may be stopped with an error, which names nothing of the hub; no other event shows its text.
    assert "handbook text" not in json.dumps([e for e in events if e["type"] != "error"])
    assert all("handbook text" not in received for received in client.providers.local.answering.received)
    async with client.sessions() as db:
        [record] = list(await db.scalars(select(QuestionRecord)))
    assert record.found == []
