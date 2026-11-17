"""A system administrator names a hub administrator for a hub that has no active one (ADR 0008).

This is the only way the global role reaches into a hub.
"""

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
from tests.test_hub_directory import STARTER_HUB, hub_directory


async def create_hub(client: AsyncClient, token: str, name: str) -> dict:
    """`token`'s system administrator creates a hub and is its only hub administrator."""
    resp = await client.post("/hubs", headers=auth_header(token), json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _hub_without_an_active_hub_administrator(client: AsyncClient) -> dict:
    """A hub whose only hub administrator was deactivated, and a system administrator who is not a member of it."""
    first, first_token = await _first_registrant(client)
    former, former_token = await _system_administrator(client, first_token, "former@example.com")
    hub = await create_hub(client, former_token, "Abandoned")
    await _set_active(client, first_token, former["id"], False)
    return {"hub_id": hub["id"], "first": first, "first_token": first_token, "former": former}


async def _set_active(client: AsyncClient, token: str, user_id: str, is_active: bool) -> None:
    resp = await client.patch(f"/users/{user_id}", headers=auth_header(token), json={"is_active": is_active})
    assert resp.status_code == 200, resp.text


async def name_hub_administrator(client: AsyncClient, token: str, hub_id: str, user_id: str):
    return await client.post(
        f"/admin/hubs/{hub_id}/hub-administrator", headers=auth_header(token), json={"user_id": user_id}
    )


async def _hub_roles(client: AsyncClient, token: str, hub_id: str) -> dict[str, str]:
    """The hub's list of members, as a hub administrator gets it: hub role by user."""
    resp = await client.get(f"/hubs/{hub_id}/members", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return {m["user_id"]: m["role"] for m in resp.json()}


async def test_a_system_administrator_who_is_not_a_member_names_a_user_who_then_manages_the_hub(
    client: AsyncClient,
):
    ctx = await _hub_without_an_active_hub_administrator(client)
    hub_id, first_token, former = ctx["hub_id"], ctx["first_token"], ctx["former"]
    heir = await create_user(client, first_token, "heir@example.com")
    viewer = await create_user(client, first_token, "viewer@example.com")
    assert (await hub_directory(client, first_token))["Abandoned"]["has_active_hub_administrator"] is False

    named = await name_hub_administrator(client, first_token, hub_id, heir["id"])

    assert named.status_code == 200, named.text
    assert named.json()["user_id"] == heir["id"]
    assert named.json()["role"] == "admin"
    assert (await hub_directory(client, first_token))["Abandoned"]["has_active_hub_administrator"] is True
    # The named user manages the hub: they read its list of members, are on it, and give hub roles.
    heir_token = await login(client, "heir@example.com")
    assert await _hub_roles(client, heir_token, hub_id) == {former["id"]: "admin", heir["id"]: "admin"}
    added = await client.post(
        f"/hubs/{hub_id}/members", headers=auth_header(heir_token), json={"user_id": viewer["id"], "role": "viewer"}
    )
    assert added.status_code == 200, added.text
    # The system administrator who named them is still outside the hub.
    assert (await client.get(f"/hubs/{hub_id}/members", headers=auth_header(first_token))).status_code == 403


async def test_a_system_administrator_names_themselves_and_from_then_on_reads_the_hub_as_a_member(
    client: AsyncClient,
):
    ctx = await _hub_without_an_active_hub_administrator(client)
    hub_id, first, first_token = ctx["hub_id"], ctx["first"], ctx["first_token"]
    headers = auth_header(first_token)
    assert (await client.get(f"/hubs/{hub_id}/pages", headers=headers)).status_code == 403

    named = await name_hub_administrator(client, first_token, hub_id, first["id"])

    assert named.status_code == 200, named.text
    assert (await client.get(f"/hubs/{hub_id}/pages", headers=headers)).status_code == 200
    my_role = await client.get(f"/hubs/{hub_id}/my-role", headers=headers)
    assert my_role.status_code == 200, my_role.text
    assert my_role.json()["role"] == "admin"
    assert hub_id in [hub["id"] for hub in (await client.get("/hubs", headers=headers)).json()]
    assert (await _hub_roles(client, first_token, hub_id))[first["id"]] == "admin"


async def test_naming_is_refused_for_a_hub_that_has_an_active_hub_administrator_whoever_is_named(
    client: AsyncClient,
):
    # Each system administrator is the only hub administrator of one hub and not a member of the other.
    first, first_token = await _first_registrant(client)
    second, second_token = await _system_administrator(client, first_token, "second@example.com")
    plain = await create_user(client, first_token, "plain@example.com")
    led = await create_hub(client, second_token, "Led")

    for user in (first, second, plain):
        resp = await name_hub_administrator(client, first_token, led["id"], user["id"])
        assert resp.status_code == 409, resp.text
        assert "already has an active hub administrator" in resp.json()["detail"]

    assert await _hub_roles(client, second_token, led["id"]) == {second["id"]: "admin"}
    # The hub's own hub administrator is refused here too: inside the hub they give hub roles as a member.
    starter_hub_id = (await hub_directory(client, first_token))[STARTER_HUB]["id"]
    resp = await name_hub_administrator(client, first_token, starter_hub_id, plain["id"])
    assert resp.status_code == 409, resp.text
    assert await _hub_roles(client, first_token, starter_hub_id) == {first["id"]: "admin"}


async def test_a_user_with_the_global_role_user_is_refused_and_nobody_is_named(client: AsyncClient):
    ctx = await _hub_without_an_active_hub_administrator(client)
    hub_id, first, first_token = ctx["hub_id"], ctx["first"], ctx["first_token"]
    plain = await create_user(client, first_token, "plain@example.com")
    plain_token = await login(client, "plain@example.com")

    resp = await name_hub_administrator(client, plain_token, hub_id, plain["id"])

    assert resp.status_code == 403, resp.text
    unauthenticated = await client.post(f"/admin/hubs/{hub_id}/hub-administrator", json={"user_id": plain["id"]})
    assert unauthenticated.status_code == 401
    assert (await hub_directory(client, first_token))["Abandoned"]["has_active_hub_administrator"] is False
    assert (await client.get(f"/hubs/{hub_id}/my-role", headers=auth_header(plain_token))).status_code == 403
    # Still open to a system administrator.
    assert (await name_hub_administrator(client, first_token, hub_id, first["id"])).status_code == 200


async def test_a_member_with_a_lower_hub_role_has_it_raised(client: AsyncClient):
    first, first_token = await _first_registrant(client)
    former, former_token = await _system_administrator(client, first_token, "former@example.com")
    editor = await create_user(client, first_token, "editor@example.com")
    hub = await create_hub(client, former_token, "Abandoned")
    added = await client.post(
        f"/hubs/{hub['id']}/members",
        headers=auth_header(former_token),
        json={"user_id": editor["id"], "role": "editor"},
    )
    assert added.status_code == 200, added.text
    await _set_active(client, first_token, former["id"], False)

    named = await name_hub_administrator(client, first_token, hub["id"], editor["id"])

    assert named.status_code == 200, named.text
    editor_token = await login(client, "editor@example.com")
    assert await _hub_roles(client, editor_token, hub["id"]) == {former["id"]: "admin", editor["id"]: "admin"}


async def test_a_reactivated_hub_administrator_keeps_their_hub_role_so_the_hub_has_two(client: AsyncClient):
    ctx = await _hub_without_an_active_hub_administrator(client)
    hub_id, first_token, former = ctx["hub_id"], ctx["first_token"], ctx["former"]
    heir = await create_user(client, first_token, "heir@example.com")
    assert (await name_hub_administrator(client, first_token, hub_id, heir["id"])).status_code == 200

    await _set_active(client, first_token, former["id"], True)

    # Both manage the hub, and either may now be given another hub role: neither is the last one.
    former_token = await login(client, "former@example.com")
    assert await _hub_roles(client, former_token, hub_id) == {former["id"]: "admin", heir["id"]: "admin"}
    demoted = await client.post(
        f"/hubs/{hub_id}/members", headers=auth_header(former_token), json={"user_id": heir["id"], "role": "viewer"}
    )
    assert demoted.status_code == 200, demoted.text
    assert (await hub_directory(client, first_token))["Abandoned"]["has_active_hub_administrator"] is True


async def test_naming_a_deactivated_user_an_unknown_user_or_in_an_unknown_hub_is_refused(client: AsyncClient):
    ctx = await _hub_without_an_active_hub_administrator(client)
    hub_id, first, first_token, former = ctx["hub_id"], ctx["first"], ctx["first_token"], ctx["former"]
    unknown = "00000000-0000-0000-0000-000000000000"

    # Naming the deactivated hub administrator again would leave the hub as it is: without an active one.
    deactivated = await name_hub_administrator(client, first_token, hub_id, former["id"])
    assert deactivated.status_code == 400, deactivated.text
    assert "deactivated" in deactivated.json()["detail"]
    unknown_user = await name_hub_administrator(client, first_token, hub_id, unknown)
    assert unknown_user.status_code == 404, unknown_user.text
    assert unknown_user.json()["detail"] == "User not found"
    unknown_hub = await name_hub_administrator(client, first_token, unknown, first["id"])
    assert unknown_hub.status_code == 404, unknown_hub.text

    assert (await hub_directory(client, first_token))["Abandoned"]["has_active_hub_administrator"] is False
