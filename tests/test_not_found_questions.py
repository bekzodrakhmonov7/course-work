"""A hub administrator reads the questions asked in their hub that ended "not found": the text, the reason and the
time, newest first, and not who asked. It is read only, archived hub or not.

The questions are asked over HTTP with the fake answering model of `tests.test_not_found`.
"""

from tests.api import WikiClient, add_system_administrator, add_user, auth_header, signed_in
from tests.hubs import add_member, create_hub
from tests.test_chat import start_session
from tests.test_not_found import ask, handbook


async def listed(client: WikiClient, hub_id: str, headers: dict) -> list[dict]:
    response = await client.get(f"/hubs/{hub_id}/not-found-questions", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_list_holds_the_hubs_not_found_questions_newest_first_without_who_asked(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask(client, token, session_id, "Kas yra atostogos?", ["[[NOT FOUND: unrelated]]"])
    client.clock.pass_(minutes=1)
    await ask(client, token, session_id, "handbook", ["The handbook says so."])
    client.clock.pass_(minutes=1)
    await ask(client, token, session_id, "What about holidays?", ["[[NOT FOUND: unanswered]]"])
    client.clock.pass_(minutes=1)
    await ask(client, token, session_id, "What about holidays?", ["[[NOT FOUND: unanswered]]"])
    # A question of another hub is not on this hub's list.
    other = await create_hub(client, token, "Other")
    await ask(client, token, await start_session(client, token, other["id"]), "Anything?", [])

    assert await listed(client, hub_id, auth_header(token)) == [
        {"question": "What about holidays?", "reason": "unanswered", "asked_at": "2026-11-17T09:33:00Z"},
        {"question": "What about holidays?", "reason": "unanswered", "asked_at": "2026-11-17T09:32:00Z"},
        {"question": "Kas yra atostogos?", "reason": "unrelated", "asked_at": "2026-11-17T09:30:00Z"},
    ]


async def test_only_a_hub_administrator_of_the_hub_reads_the_list(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask(client, token, session_id, "What about holidays?", ["[[NOT FOUND: unanswered]]"])
    editor = await add_user(client, "editor@example.com")
    viewer = await add_user(client, "viewer@example.com")
    stranger = await add_user(client, "stranger@example.com")
    # A system administrator who is a viewer of the hub, and one who is not a member.
    system_viewer = await add_system_administrator(client, "system-viewer@example.com")
    system_outsider = await add_system_administrator(client, "system-outsider@example.com")
    for user, role in ((editor, "editor"), (viewer, "viewer"), (system_viewer, "viewer")):
        await add_member(client, token, hub_id, user["id"], role)

    refusals = {}
    for user in (editor, viewer, stranger, system_viewer, system_outsider):
        response = await client.get(f"/hubs/{hub_id}/not-found-questions", headers=signed_in(user))
        refusals[user["email"]] = (response.status_code, response.json()["detail"])

    assert refusals == {
        "editor@example.com": (403, "Insufficient hub role"),
        "viewer@example.com": (403, "Insufficient hub role"),
        "stranger@example.com": (403, "Hub access required"),
        "system-viewer@example.com": (403, "Insufficient hub role"),
        "system-outsider@example.com": (403, "Hub access required"),
    }


async def test_the_list_is_read_in_an_archived_hub(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask(client, token, session_id, "What about holidays?", ["[[NOT FOUND: unanswered]]"])

    archived = await client.post(f"/admin/hubs/{hub_id}/archive", headers=auth_header(token))
    assert archived.status_code == 200, archived.text

    assert [q["question"] for q in await listed(client, hub_id, auth_header(token))] == ["What about holidays?"]
