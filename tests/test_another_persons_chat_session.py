"""Nobody sees, renames or deletes another person's chat session, nor asks in it (FR-09).

This includes a hub administrator and a system administrator, whether a member of the hub, its hub administrator or
neither. Each gets the answer of a session that is not there, and the session stays as its owner left it.
"""

from uuid import uuid4

import pytest
from httpx import AsyncClient

from tests.api import add_first_system_administrator, add_system_administrator, add_user, auth_header, login, security_events
from tests.hubs import add_member, create_hub
from tests.test_chat import ask, start_session
from tests.test_renaming_a_chat_session import rename

# Who the other person is: how they are stored, and their hub role in the session's hub (None: not a member).
OTHERS = {
    "a viewer": (add_user, "viewer"),
    "an editor": (add_user, "editor"),
    "a hub administrator": (add_user, "admin"),
    "a system administrator who is a viewer": (add_system_administrator, "viewer"),
    "a system administrator who is a hub administrator": (add_system_administrator, "admin"),
    "a system administrator who is not a member": (add_system_administrator, None),
}


async def owners_view(client: AsyncClient, token: str, session_id: str) -> dict:
    read = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert read.status_code == 200, read.text
    session = read.json()
    return {"title": session["title"], "messages": [(m["role"], m["content"]) for m in session["messages"]]}


@pytest.mark.parametrize("other", OTHERS)
async def test_another_person_neither_sees_nor_renames_nor_deletes_nor_asks_in_a_chat_session(
    client: AsyncClient, other: str
):
    await add_first_system_administrator(client, "root@example.com")
    root_token = await login(client, "root@example.com")
    hub_id = (await create_hub(client, root_token, "Tea"))["id"]
    owner = await add_user(client, "owner@example.com")
    await add_member(client, root_token, hub_id, owner["id"], "viewer")
    owner_token = await login(client, "owner@example.com")
    session_id = await start_session(client, owner_token, hub_id, "Mine")
    assert (await ask(client, owner_token, session_id, "When is tea?")).status_code == 200
    before = await owners_view(client, owner_token, session_id)

    store, hub_role = OTHERS[other]
    person = await store(client, "other@example.com")
    if hub_role:
        await add_member(client, root_token, hub_id, person["id"], hub_role)
    token = await login(client, "other@example.com")

    listed = await client.get("/chat/sessions", headers=auth_header(token), params={"hub_id": hub_id})
    assert (listed.status_code, listed.json()) == (200, [])
    assert (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).status_code == 404
    assert (await rename(client, token, session_id, "Theirs")).status_code == 404
    assert (await ask(client, token, session_id, "Asked by another")).status_code == 404
    assert (await client.delete(f"/chat/sessions/{session_id}", headers=auth_header(token))).status_code == 404

    assert await owners_view(client, owner_token, session_id) == before
    assert before["messages"][0] == ("user", "When is tea?")

    # Each was refused as a session that is not there, and recorded as one (SR-14).
    refused = [
        (e["type"], e["actor"]["email"], e["object_type"], e["object_id"], e["hub"], e["details"])
        for e in await security_events(client, outcome="refused")
    ]
    assert refused == [
        ("access_refused", "other@example.com", "chat_session", session_id, None, {"act": act, "refusal": "not_found"})
        for act in ("delete_chat_session", "create_chat_message", "rename_chat_session", "get_chat_session")
    ]


async def test_another_persons_chat_session_is_answered_and_recorded_as_one_that_does_not_exist(client: AsyncClient):
    await add_first_system_administrator(client, "root@example.com")
    root_token = await login(client, "root@example.com")
    hub_id = (await create_hub(client, root_token, "Tea"))["id"]
    owner = await add_user(client, "owner@example.com")
    await add_member(client, root_token, hub_id, owner["id"], "viewer")
    session_id = await start_session(client, await login(client, "owner@example.com"), hub_id, "Mine")
    await add_user(client, "other@example.com")
    token = await login(client, "other@example.com")
    nowhere = str(uuid4())

    theirs = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    missing = await client.get(f"/chat/sessions/{nowhere}", headers=auth_header(token))

    assert (theirs.status_code, theirs.content) == (missing.status_code, missing.content)
    recorded = [
        {key: value for key, value in event.items() if key != "occurred_at"}
        for event in await security_events(client, outcome="refused")
    ]
    assert recorded == [
        {**recorded[1], "object_id": nowhere},
        {**recorded[0], "object_id": session_id},
    ]
