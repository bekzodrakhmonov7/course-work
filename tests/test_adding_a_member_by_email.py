"""A hub administrator adds a member by the user's email address, with no list of users (ADR 0008)."""

from httpx import AsyncClient

from tests.hubs import assign_member, assign_member_by_email, create_hub, hub_roles
from tests.api import add_first_system_administrator, add_user
from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    auth_header,
    client,
    fake_storage,
    login,
)


async def _hub_led_by_a_user(client: AsyncClient) -> dict:
    """A hub whose only member is its hub administrator "lead", whose global role is `user`.

    The first registrant, a system administrator, created the hub and is not a member of it.
    "newcomer" is a user who is not a member either.
    """
    root = await add_first_system_administrator(client, "root@example.com")
    root_token = await login(client, "root@example.com")
    lead = await add_user(client, "lead@example.com")
    newcomer = await add_user(client, "newcomer@example.com")
    hub = await create_hub(client, root_token, hub_administrator_id=lead["id"])
    lead_token = await login(client, "lead@example.com")
    return {
        "hub_id": hub["id"],
        "root": root,
        "root_token": root_token,
        "lead": lead,
        "lead_token": lead_token,
        "newcomer": newcomer,
    }


async def test_a_hub_administrator_whose_global_role_is_user_adds_a_user_by_email_address(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    hub_id, lead_token, newcomer = ctx["hub_id"], ctx["lead_token"], ctx["newcomer"]

    added = await assign_member_by_email(client, lead_token, hub_id, "newcomer@example.com", "editor")

    assert added.status_code == 200, added.text
    assert added.json()["user_id"] == newcomer["id"]
    assert added.json()["role"] == "editor"
    assert await hub_roles(client, lead_token, hub_id) == {ctx["lead"]["id"]: "admin", newcomer["id"]: "editor"}
    # The new member reads the hub as a member does.
    newcomer_token = await login(client, "newcomer@example.com")
    my_role = await client.get(f"/hubs/{hub_id}/my-role", headers=auth_header(newcomer_token))
    assert my_role.json() == {"role": "editor"}


async def test_the_address_is_compared_as_signing_in_compares_it(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)

    added = await assign_member_by_email(client, ctx["lead_token"], ctx["hub_id"], "Newcomer@Example.COM", "viewer")

    assert added.status_code == 200, added.text
    assert added.json()["user_id"] == ctx["newcomer"]["id"]


async def test_an_address_that_belongs_to_no_user_is_refused_and_nobody_is_added(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    hub_id, lead_token = ctx["hub_id"], ctx["lead_token"]

    # A part of a user's address is not that user's address.
    for address in ("nobody@example.com", "newcomer@example", "newcomer"):
        refused = await assign_member_by_email(client, lead_token, hub_id, address, "viewer")
        assert refused.status_code == 404, refused.text
        assert refused.json()["detail"] == "No user has this email address."

    assert await hub_roles(client, lead_token, hub_id) == {ctx["lead"]["id"]: "admin"}


async def test_only_a_hub_administrator_adds_a_member_by_email_address(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    hub_id, root_token, lead_token = ctx["hub_id"], ctx["root_token"], ctx["lead_token"]
    for name, role in (("editor", "editor"), ("viewer", "viewer")):
        await add_user(client, f"{name}@example.com")
        assert (await assign_member_by_email(client, lead_token, hub_id, f"{name}@example.com", role)).status_code == 200
    members_before = await hub_roles(client, lead_token, hub_id)
    refused_tokens = {
        "an editor": await login(client, "editor@example.com"),
        "a viewer": await login(client, "viewer@example.com"),
        "a user who is not a member": await login(client, "newcomer@example.com"),
        "a system administrator who is not a member": root_token,
    }

    for who, token in refused_tokens.items():
        refused = await assign_member_by_email(client, token, hub_id, "newcomer@example.com", "admin")
        assert refused.status_code == 403, f"{who}: {refused.text}"
        # Refused before the address is looked at: an unknown one gets the same answer.
        unknown = await assign_member_by_email(client, token, hub_id, "nobody@example.com", "viewer")
        assert unknown.status_code == 403, f"{who}: {unknown.text}"

    assert await hub_roles(client, lead_token, hub_id) == members_before


async def test_the_address_of_the_last_active_hub_administrator_does_not_demote_them(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    hub_id, lead_token = ctx["hub_id"], ctx["lead_token"]

    refused = await assign_member_by_email(client, lead_token, hub_id, "lead@example.com", "viewer")

    assert refused.status_code == 400, refused.text
    assert "last active hub administrator" in refused.json()["detail"]
    assert await hub_roles(client, lead_token, hub_id) == {ctx["lead"]["id"]: "admin"}


async def test_a_deactivated_user_is_not_added_by_email_address(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    hub_id, lead_token = ctx["hub_id"], ctx["lead_token"]
    deactivated = await client.patch(
        f"/users/{ctx['newcomer']['id']}", headers=auth_header(ctx["root_token"]), json={"is_active": False}
    )
    assert deactivated.status_code == 200, deactivated.text

    refused = await assign_member_by_email(client, lead_token, hub_id, "newcomer@example.com", "viewer")

    assert refused.status_code == 400, refused.text
    assert refused.json()["detail"] == "A deactivated user cannot be added to a hub."
    assert await hub_roles(client, lead_token, hub_id) == {ctx["lead"]["id"]: "admin"}


async def test_a_deactivated_user_is_not_added_by_user_id_either(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    hub_id, lead_token = ctx["hub_id"], ctx["lead_token"]
    deactivated = await client.patch(
        f"/users/{ctx['newcomer']['id']}", headers=auth_header(ctx["root_token"]), json={"is_active": False}
    )
    assert deactivated.status_code == 200, deactivated.text

    refused = await assign_member(client, lead_token, hub_id, ctx["newcomer"]["id"], "viewer")

    assert refused.status_code == 400, refused.text
    assert refused.json()["detail"] == "A deactivated user cannot be added to a hub."
    assert await hub_roles(client, lead_token, hub_id) == {ctx["lead"]["id"]: "admin"}


async def test_the_list_of_members_carries_each_members_name_and_email_address(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    hub_id, lead_token = ctx["hub_id"], ctx["lead_token"]
    members_url = f"/hubs/{hub_id}/members"

    added = await assign_member_by_email(client, lead_token, hub_id, "newcomer@example.com", "viewer")
    listed = await client.get(members_url, headers=auth_header(lead_token))

    # `create_user` names a user after the local part of their address.
    assert (added.json()["email"], added.json()["full_name"]) == ("newcomer@example.com", "newcomer")
    assert listed.status_code == 200, listed.text
    assert {(m["email"], m["full_name"], m["role"]) for m in listed.json()} == {
        ("lead@example.com", "lead", "admin"),
        ("newcomer@example.com", "newcomer", "viewer"),
    }
    # Still a hub administrator's list: a viewer and a system administrator who is not a member are refused.
    newcomer_token = await login(client, "newcomer@example.com")
    for token in (newcomer_token, ctx["root_token"]):
        assert (await client.get(members_url, headers=auth_header(token))).status_code == 403


async def test_each_membership_says_who_gave_its_hub_role(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    hub_id, lead_token = ctx["hub_id"], ctx["lead_token"]

    added = await assign_member_by_email(client, lead_token, hub_id, "newcomer@example.com", "viewer")
    assert added.json()["granted_by"] == ctx["lead"]["id"]
    listed = await client.get(f"/hubs/{hub_id}/members", headers=auth_header(lead_token))

    # The system administrator gave the first hub administrator theirs, creating the hub.
    assert {m["user_id"]: m["granted_by"] for m in listed.json()} == {
        ctx["lead"]["id"]: ctx["root"]["id"],
        ctx["newcomer"]["id"]: ctx["lead"]["id"],
    }


async def test_a_request_names_the_user_by_id_or_by_email_address_not_both_and_not_neither(client: AsyncClient):
    ctx = await _hub_led_by_a_user(client)
    url, headers = f"/hubs/{ctx['hub_id']}/members", auth_header(ctx["lead_token"])

    both = await client.post(
        url, headers=headers, json={"user_id": ctx["newcomer"]["id"], "email": "newcomer@example.com", "role": "viewer"}
    )
    neither = await client.post(url, headers=headers, json={"role": "viewer"})

    assert both.status_code == 422, both.text
    assert neither.status_code == 422, neither.text
    assert await hub_roles(client, ctx["lead_token"], ctx["hub_id"]) == {ctx["lead"]["id"]: "admin"}
