"""A hub is created together with its first hub administrator (ADR 0008)."""

import uuid

from httpx import AsyncClient

from tests.hubs import create_hub
from tests.api import add_user
from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    _signed_in_first_system_administrator,
    auth_header,
    client,
    fake_storage,
    login,
)

STARTER_HUB = "Starter Hub"


async def _hub_names(client: AsyncClient, token: str) -> list[str]:
    """The names in `token`'s user's list of hubs."""
    resp = await client.get("/hubs", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return sorted(hub["name"] for hub in resp.json())


async def _all_hub_names(client: AsyncClient, system_administrator_token: str) -> list[str]:
    """The names of every hub there is, from the hub directory."""
    resp = await client.get("/admin/hubs", headers=auth_header(system_administrator_token))
    assert resp.status_code == 200, resp.text
    return sorted(entry["name"] for entry in resp.json())


async def test_creating_a_hub_without_naming_a_hub_administrator_is_rejected(client: AsyncClient):
    _, token = await _signed_in_first_system_administrator(client)

    resp = await client.post("/hubs", headers=auth_header(token), json={"name": "Nobody's hub"})

    assert resp.status_code == 422, resp.text
    assert await _all_hub_names(client, token) == [STARTER_HUB]


async def test_the_named_user_becomes_the_hub_administrator_and_the_creator_stays_outside(client: AsyncClient):
    _, creator_token = await _signed_in_first_system_administrator(client)
    ann = await add_user(client, "ann@example.com")
    ann_token = await login(client, "ann@example.com")

    hub = await create_hub(client, creator_token, "Ann's hub", hub_administrator_id=ann["id"])
    hub_url = f"/hubs/{hub['id']}"

    # The named user is a member with the hub role hub administrator, and the only member.
    my_role = await client.get(f"{hub_url}/my-role", headers=auth_header(ann_token))
    assert my_role.status_code == 200, my_role.text
    assert my_role.json()["role"] == "admin"
    members = await client.get(f"{hub_url}/members", headers=auth_header(ann_token))
    assert [(m["user_id"], m["role"]) for m in members.json()] == [(ann["id"], "admin")]
    assert await _hub_names(client, ann_token) == ["Ann's hub"]

    # The creator is not a member: the hub is not in their list and they are refused inside it.
    assert await _hub_names(client, creator_token) == [STARTER_HUB]
    creator = auth_header(creator_token)
    refusals = {
        "read the hub": await client.get(hub_url, headers=creator),
        "my role": await client.get(f"{hub_url}/my-role", headers=creator),
        "list pages": await client.get(f"{hub_url}/pages", headers=creator),
        "create a page": await client.post(f"{hub_url}/pages", headers=creator, json={"title": "T", "content": "x"}),
        "list members": await client.get(f"{hub_url}/members", headers=creator),
    }
    assert {act: resp.status_code for act, resp in refusals.items()} == dict.fromkeys(refusals, 403)


async def test_naming_yourself_makes_you_the_hub_administrator(client: AsyncClient):
    me, token = await _signed_in_first_system_administrator(client)

    hub = await create_hub(client, token, "My hub", hub_administrator_id=me["id"])

    my_role = await client.get(f"/hubs/{hub['id']}/my-role", headers=auth_header(token))
    assert my_role.status_code == 200, my_role.text
    assert my_role.json()["role"] == "admin"
    assert await _hub_names(client, token) == ["My hub", STARTER_HUB]


async def test_naming_a_user_who_does_not_exist_is_refused_and_leaves_no_hub(client: AsyncClient):
    _, token = await _signed_in_first_system_administrator(client)

    resp = await client.post(
        "/hubs",
        headers=auth_header(token),
        json={"name": "Ghost hub", "hub_administrator_id": str(uuid.uuid4())},
    )

    assert resp.status_code == 404, resp.text
    assert await _all_hub_names(client, token) == [STARTER_HUB]


async def test_naming_a_deactivated_user_is_refused_and_leaves_no_hub(client: AsyncClient):
    _, token = await _signed_in_first_system_administrator(client)
    gone = await add_user(client, "gone@example.com")
    deactivated = await client.patch(f"/users/{gone['id']}", headers=auth_header(token), json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text

    resp = await client.post(
        "/hubs", headers=auth_header(token), json={"name": "Dormant hub", "hub_administrator_id": gone["id"]}
    )

    assert resp.status_code == 400, resp.text
    assert await _all_hub_names(client, token) == [STARTER_HUB]


async def test_a_user_with_the_global_role_user_is_refused_on_creating_a_hub(client: AsyncClient):
    _, first_token = await _signed_in_first_system_administrator(client)
    plain = await add_user(client, "plain@example.com")
    plain_token = await login(client, "plain@example.com")

    resp = await client.post(
        "/hubs", headers=auth_header(plain_token), json={"name": "Mine", "hub_administrator_id": plain["id"]}
    )

    assert resp.status_code == 403, resp.text
    assert await _all_hub_names(client, first_token) == [STARTER_HUB]


async def test_the_starter_hub_has_the_first_system_administrator_as_its_hub_administrator(client: AsyncClient):
    me, token = await _signed_in_first_system_administrator(client)

    hubs = await client.get("/hubs", headers=auth_header(token))
    assert [hub["name"] for hub in hubs.json()] == [STARTER_HUB]
    members = await client.get(f"/hubs/{hubs.json()[0]['id']}/members", headers=auth_header(token))

    assert [(m["user_id"], m["role"]) for m in members.json()] == [(me["id"], "admin")]
