"""The owner of a chat session renames it; nobody else does."""

from httpx import AsyncClient, Response

from tests.api import add_first_system_administrator, add_user, auth_header, login
from tests.hubs import add_member, remove_member
from tests.test_archiving_hubs import archive
from tests.test_chat import start_session, starter_hub_id


async def rename(client: AsyncClient, token: str, session_id: str, title: object) -> Response:
    return await client.patch(f"/chat/sessions/{session_id}", headers=auth_header(token), json={"title": title})


async def titles(client: AsyncClient, token: str, hub_id: str) -> list[str]:
    """The titles of the user's chat sessions in the hub, in the order the list gives them."""
    listed = await client.get("/chat/sessions", headers=auth_header(token), params={"hub_id": hub_id})
    assert listed.status_code == 200, listed.text
    return [s["title"] for s in listed.json()]


async def test_the_owner_renames_a_chat_session_and_it_keeps_its_place_in_the_list(client: AsyncClient):
    await add_first_system_administrator(client, "owner@example.com")
    token = await login(client, "owner@example.com")
    hub_id = await starter_hub_id(client, token)
    older_id = await start_session(client, token, hub_id, "Older")
    await start_session(client, token, hub_id, "Newer")
    assert await titles(client, token, hub_id) == ["Newer", "Older"]

    renamed = await rename(client, token, older_id, "Holiday rules")

    assert renamed.status_code == 200, renamed.text
    assert (renamed.json()["id"], renamed.json()["title"]) == (older_id, "Holiday rules")
    read = await client.get(f"/chat/sessions/{older_id}", headers=auth_header(token))
    assert read.json()["title"] == "Holiday rules"
    assert await titles(client, token, hub_id) == ["Newer", "Holiday rules"]


async def test_a_title_is_kept_without_the_spaces_around_it_and_is_neither_empty_nor_over_255_characters(
    client: AsyncClient,
):
    await add_first_system_administrator(client, "owner@example.com")
    token = await login(client, "owner@example.com")
    hub_id = await starter_hub_id(client, token)
    session_id = await start_session(client, token, hub_id, "Kept")

    for refused_title in ("", "   ", "x" * 256, None):
        refused = await rename(client, token, session_id, refused_title)
        assert refused.status_code == 422, refused.text
    assert await titles(client, token, hub_id) == ["Kept"]

    assert (await rename(client, token, session_id, "  Holiday rules \n")).json()["title"] == "Holiday rules"
    assert (await rename(client, token, session_id, "x" * 255)).json()["title"] == "x" * 255


async def test_nobody_but_the_owner_renames_a_chat_session_and_the_owner_only_while_a_member_of_its_hub(
    client: AsyncClient,
):
    await add_first_system_administrator(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    hub_id = await starter_hub_id(client, admin_token)
    owner = await add_user(client, "owner@example.com")
    owner_token = await login(client, "owner@example.com")
    await add_member(client, admin_token, hub_id, owner["id"], "viewer")
    session_id = await start_session(client, owner_token, hub_id, "Mine")

    # A hub administrator and system administrator of the same hub gets the answer of a session that is not there.
    assert (await rename(client, admin_token, session_id, "Theirs")).status_code == 404
    assert (await rename(client, admin_token, "12345678-1234-1234-1234-123456789abc", "None")).status_code == 404

    assert (await remove_member(client, admin_token, hub_id, owner["id"])).status_code == 204
    assert (await rename(client, owner_token, session_id, "From outside")).status_code == 404

    await add_member(client, admin_token, hub_id, owner["id"], "viewer")
    assert await titles(client, owner_token, hub_id) == ["Mine"]


async def test_the_owner_renames_a_chat_session_of_an_archived_hub(client: AsyncClient):
    await add_first_system_administrator(client, "owner@example.com")
    token = await login(client, "owner@example.com")
    hub_id = await starter_hub_id(client, token)
    session_id = await start_session(client, token, hub_id, "Before")
    assert (await archive(client, token, hub_id)).status_code == 200

    renamed = await rename(client, token, session_id, "After")

    assert renamed.status_code == 200, renamed.text
    assert await titles(client, token, hub_id) == ["After"]
