"""A hub's last active hub administrator keeps the role (ADR 0008)."""

from httpx import AsyncClient

from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    auth_header,
    client,
    create_user,
    fake_storage,
    login,
    register,
)


async def _hub_with_its_only_hub_administrator(client: AsyncClient) -> dict:
    """The first registrant creates a hub and is its only hub administrator."""
    creator = await register(client, "creator@example.com")
    token = await login(client, "creator@example.com")
    hub = await client.post("/hubs", headers=auth_header(token), json={"name": "Hub"})
    assert hub.status_code == 201, hub.text
    return {"hub_id": hub.json()["id"], "creator": creator, "token": token}


async def _assign(client: AsyncClient, token: str, hub_id: str, user_id: str, role: str):
    return await client.post(
        f"/hubs/{hub_id}/members", headers=auth_header(token), json={"user_id": user_id, "role": role}
    )


async def _hub_roles(client: AsyncClient, token: str, hub_id: str) -> dict[str, str]:
    resp = await client.get(f"/hubs/{hub_id}/members", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return {m["user_id"]: m["role"] for m in resp.json()}


async def test_a_hubs_only_hub_administrator_cannot_make_themselves_an_editor_or_a_viewer(client: AsyncClient):
    ctx = await _hub_with_its_only_hub_administrator(client)

    for role in ("editor", "viewer"):
        resp = await _assign(client, ctx["token"], ctx["hub_id"], ctx["creator"]["id"], role)
        assert resp.status_code == 400, resp.text
        assert "last active hub administrator" in resp.json()["detail"]

    assert await _hub_roles(client, ctx["token"], ctx["hub_id"]) == {ctx["creator"]["id"]: "admin"}


async def test_with_two_active_hub_administrators_either_can_be_given_another_hub_role(client: AsyncClient):
    ctx = await _hub_with_its_only_hub_administrator(client)
    hub_id, token, creator_id = ctx["hub_id"], ctx["token"], ctx["creator"]["id"]
    second = await create_user(client, token, "second@example.com")
    assert (await _assign(client, token, hub_id, second["id"], "admin")).status_code == 200

    # The second one steps down and comes back; then the first one is stepped down by the second.
    demoted = await _assign(client, token, hub_id, second["id"], "editor")
    assert demoted.status_code == 200, demoted.text
    assert demoted.json()["role"] == "editor"
    assert (await _assign(client, token, hub_id, second["id"], "admin")).status_code == 200
    second_token = await login(client, "second@example.com")
    demoted = await _assign(client, second_token, hub_id, creator_id, "viewer")
    assert demoted.status_code == 200, demoted.text

    assert await _hub_roles(client, second_token, hub_id) == {creator_id: "viewer", second["id"]: "admin"}


async def test_a_deactivated_hub_administrator_does_not_count_so_the_remaining_one_is_the_last(client: AsyncClient):
    ctx = await _hub_with_its_only_hub_administrator(client)
    hub_id, token, creator_id = ctx["hub_id"], ctx["token"], ctx["creator"]["id"]
    second = await create_user(client, token, "second@example.com")
    assert (await _assign(client, token, hub_id, second["id"], "admin")).status_code == 200
    deactivated = await client.patch(f"/users/{second['id']}", headers=auth_header(token), json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text

    resp = await _assign(client, token, hub_id, creator_id, "editor")

    assert resp.status_code == 400, resp.text
    assert "last active hub administrator" in resp.json()["detail"]
    assert (await _hub_roles(client, token, hub_id))[creator_id] == "admin"


async def test_naming_the_last_hub_administrator_hub_administrator_again_is_accepted(client: AsyncClient):
    ctx = await _hub_with_its_only_hub_administrator(client)

    resp = await _assign(client, ctx["token"], ctx["hub_id"], ctx["creator"]["id"], "admin")

    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "admin"


async def test_deactivating_a_hubs_only_hub_administrator_succeeds(client: AsyncClient):
    ctx = await _hub_with_its_only_hub_administrator(client)
    hub_id, token, creator_id = ctx["hub_id"], ctx["token"], ctx["creator"]["id"]
    # A system administrator cannot deactivate themselves, so the hub passes to another hub administrator first.
    second = await create_user(client, token, "second@example.com")
    assert (await _assign(client, token, hub_id, second["id"], "admin")).status_code == 200
    assert (await _assign(client, token, hub_id, creator_id, "viewer")).status_code == 200

    resp = await client.patch(f"/users/{second['id']}", headers=auth_header(token), json={"is_active": False})

    assert resp.status_code == 200, resp.text
    assert resp.json()["is_active"] is False
