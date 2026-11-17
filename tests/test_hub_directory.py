"""The hub directory: every hub, for system administrators, with nothing of what a hub holds."""

from httpx import AsyncClient

from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    _first_registrant,
    _system_administrator,
    auth_header,
    client,
    create_user,
    fake_storage,
    login,
)

STARTER_HUB = "Starter Hub"


async def hub_directory(client: AsyncClient, token: str) -> dict[str, dict]:
    """The hub directory as `token`'s user gets it, by hub name."""
    resp = await client.get("/admin/hubs", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return {entry["name"]: entry for entry in resp.json()}


async def test_a_system_administrator_gets_every_hub_the_ones_they_are_not_a_member_of_included(
    client: AsyncClient,
):
    _, first_token = await _first_registrant(client)
    _, second_token = await _system_administrator(client, first_token, "second@example.com")
    created = await client.post(
        "/hubs", headers=auth_header(first_token), json={"name": "Research", "description": "Lab notes"}
    )
    assert created.status_code == 201, created.text

    # The second system administrator was never made a member of either hub.
    directory = await hub_directory(client, second_token)

    assert set(directory) == {STARTER_HUB, "Research"}
    assert directory["Research"] == {
        "id": created.json()["id"],
        "name": "Research",
        "description": "Lab notes",
        "has_active_hub_administrator": True,
    }
    assert directory[STARTER_HUB]["has_active_hub_administrator"] is True


async def test_a_hub_whose_only_hub_administrator_is_deactivated_has_none_until_they_are_reactivated(
    client: AsyncClient,
):
    # The first registrant is the starter hub's only hub administrator.
    first, first_token = await _first_registrant(client)
    _, second_token = await _system_administrator(client, first_token, "second@example.com")
    viewer = await create_user(client, first_token, "viewer@example.com")
    starter_hub_id = (await hub_directory(client, second_token))[STARTER_HUB]["id"]
    added = await client.post(
        f"/hubs/{starter_hub_id}/members",
        headers=auth_header(first_token),
        json={"user_id": viewer["id"], "role": "viewer"},
    )
    assert added.status_code == 200, added.text

    async def set_active(is_active: bool) -> None:
        resp = await client.patch(
            f"/users/{first['id']}", headers=auth_header(second_token), json={"is_active": is_active}
        )
        assert resp.status_code == 200, resp.text

    await set_active(False)
    # An active member with another hub role does not count.
    assert (await hub_directory(client, second_token))[STARTER_HUB]["has_active_hub_administrator"] is False

    await set_active(True)
    assert (await hub_directory(client, second_token))[STARTER_HUB]["has_active_hub_administrator"] is True


async def test_the_hub_directory_carries_no_page_no_attachment_no_member_and_no_count_of_either(
    client: AsyncClient,
):
    # The starter hub has a page and a member.
    _, first_token = await _first_registrant(client)

    resp = await client.get("/admin/hubs", headers=auth_header(first_token))

    assert resp.status_code == 200, resp.text
    assert [set(entry) for entry in resp.json()] == [
        {"id", "name", "description", "has_active_hub_administrator"}
    ]


async def test_a_user_with_the_global_role_user_is_refused_the_hub_directory_a_hub_administrator_included(
    client: AsyncClient,
):
    _, first_token = await _first_registrant(client)
    hub_administrator = await create_user(client, first_token, "hubadmin@example.com")
    starter_hub_id = (await hub_directory(client, first_token))[STARTER_HUB]["id"]
    added = await client.post(
        f"/hubs/{starter_hub_id}/members",
        headers=auth_header(first_token),
        json={"user_id": hub_administrator["id"], "role": "admin"},
    )
    assert added.status_code == 200, added.text
    await create_user(client, first_token, "plain@example.com")

    for email in ("hubadmin@example.com", "plain@example.com"):
        resp = await client.get("/admin/hubs", headers=auth_header(await login(client, email)))
        assert resp.status_code == 403, resp.text
        assert "Starter" not in resp.text

    assert (await client.get("/admin/hubs")).status_code == 401
