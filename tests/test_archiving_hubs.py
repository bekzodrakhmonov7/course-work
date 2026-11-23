"""A system administrator archives a hub and brings it back, from the hub directory.

No membership of the hub is needed: archiving acts on the hub as a whole, as creating does (ADR 0008).
"""

from httpx import AsyncClient, Response

from tests.api import add_user, time_passes
from tests.hubs import add_member, create_hub
from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    _signed_in_first_system_administrator,
    _signed_in_system_administrator,
    auth_header,
    client,
    fake_storage,
    login,
)
from tests.test_hub_directory import hub_directory

UNKNOWN = "00000000-0000-0000-0000-000000000000"


async def archive(client: AsyncClient, token: str, hub_id: str) -> Response:
    """`token`'s user archives the hub; returns the response, accepted or refused."""
    return await client.post(f"/admin/hubs/{hub_id}/archive", headers=auth_header(token))


async def bring_back(client: AsyncClient, token: str, hub_id: str) -> Response:
    """`token`'s user brings the archived hub back; returns the response, accepted or refused."""
    return await client.post(f"/admin/hubs/{hub_id}/bring-back", headers=auth_header(token))


# The moment the wiki's clock shows in tests, as the API writes it.
NOW = "2026-11-17T09:30:00Z"


async def _hub_of_another_system_administrator(client: AsyncClient) -> dict:
    """The hub "Research" of a second system administrator, and the first one, who is not a member of it."""
    _, first_token = await _signed_in_first_system_administrator(client)
    owner, owner_token = await _signed_in_system_administrator(client, "owner@example.com")
    hub = await create_hub(client, owner_token, "Research", description="Lab notes")
    return {"hub_id": hub["id"], "first_token": first_token, "owner": owner, "owner_token": owner_token}


async def test_a_system_administrator_who_is_not_a_member_archives_a_hub_and_brings_it_back(client: AsyncClient):
    ctx = await _hub_of_another_system_administrator(client)
    hub_id, first_token = ctx["hub_id"], ctx["first_token"]
    assert (await client.get(f"/hubs/{hub_id}", headers=auth_header(first_token))).status_code == 403

    archived = await archive(client, first_token, hub_id)

    assert archived.status_code == 200, archived.text
    assert archived.json() == {
        "id": hub_id,
        "name": "Research",
        "description": "Lab notes",
        "has_active_hub_administrator": True,
        "archived_at": NOW,
        "archived_by_name": "first",
        "policy": "local_only",
        "embedding_model": {"provider": "local", "name": "fake-embedding"},
    }
    assert (await hub_directory(client, first_token))["Research"] == archived.json()

    brought_back = await bring_back(client, first_token, hub_id)

    assert brought_back.status_code == 200, brought_back.text
    assert brought_back.json() == {
        "id": hub_id,
        "name": "Research",
        "description": "Lab notes",
        "has_active_hub_administrator": True,
        "archived_at": None,
        "archived_by_name": None,
        "policy": "local_only",
        "embedding_model": {"provider": "local", "name": "fake-embedding"},
    }
    assert (await hub_directory(client, first_token))["Research"] == brought_back.json()
    # Neither act let the system administrator into the hub.
    assert (await client.get(f"/hubs/{hub_id}", headers=auth_header(first_token))).status_code == 403


async def test_a_hub_administrator_of_the_hub_and_a_user_with_no_hub_role_are_refused_both_acts(
    client: AsyncClient,
):
    ctx = await _hub_of_another_system_administrator(client)
    hub_id, first_token, owner_token = ctx["hub_id"], ctx["first_token"], ctx["owner_token"]
    hub_administrator = await add_user(client, "hubadmin@example.com")
    await add_member(client, owner_token, hub_id, hub_administrator["id"], "admin")
    await add_user(client, "plain@example.com")
    tokens = [await login(client, email) for email in ("hubadmin@example.com", "plain@example.com")]

    for token in tokens:
        refused = await archive(client, token, hub_id)
        assert refused.status_code == 403, refused.text
    assert (await client.post(f"/admin/hubs/{hub_id}/archive")).status_code == 401
    assert (await hub_directory(client, first_token))["Research"]["archived_at"] is None

    assert (await archive(client, first_token, hub_id)).status_code == 200
    for token in tokens:
        refused = await bring_back(client, token, hub_id)
        assert refused.status_code == 403, refused.text
    assert (await client.post(f"/admin/hubs/{hub_id}/bring-back")).status_code == 401
    assert (await hub_directory(client, first_token))["Research"]["archived_at"] == NOW


async def test_archiving_an_archived_hub_is_refused_and_who_archived_it_and_when_stay(client: AsyncClient):
    ctx = await _hub_of_another_system_administrator(client)
    hub_id, first_token, owner_token = ctx["hub_id"], ctx["first_token"], ctx["owner_token"]
    assert (await archive(client, first_token, hub_id)).status_code == 200
    await time_passes(client, hours=1)

    again = await archive(client, owner_token, hub_id)

    assert again.status_code == 409, again.text
    assert again.json()["detail"] == "This hub is already archived."
    entry = (await hub_directory(client, first_token))["Research"]
    assert (entry["archived_at"], entry["archived_by_name"]) == (NOW, "first")


async def test_bringing_back_a_hub_that_is_not_archived_is_refused(client: AsyncClient):
    ctx = await _hub_of_another_system_administrator(client)
    hub_id, first_token = ctx["hub_id"], ctx["first_token"]

    never_archived = await bring_back(client, first_token, hub_id)

    assert never_archived.status_code == 409, never_archived.text
    assert never_archived.json()["detail"] == "This hub is not archived."
    # Brought back once, it is not archived either.
    assert (await archive(client, first_token, hub_id)).status_code == 200
    assert (await bring_back(client, first_token, hub_id)).status_code == 200
    assert (await bring_back(client, first_token, hub_id)).status_code == 409


async def test_an_unknown_hub_is_neither_archived_nor_brought_back(client: AsyncClient):
    _, first_token = await _signed_in_first_system_administrator(client)

    for act in (archive, bring_back):
        resp = await act(client, first_token, UNKNOWN)
        assert resp.status_code == 404, resp.text
        assert resp.json()["detail"] == "Hub not found"


async def test_a_system_administrator_other_than_the_one_who_archived_a_hub_brings_it_back(client: AsyncClient):
    ctx = await _hub_of_another_system_administrator(client)
    hub_id, first_token = ctx["hub_id"], ctx["first_token"]
    _, third_token = await _signed_in_system_administrator(client, "third@example.com")
    assert (await archive(client, first_token, hub_id)).status_code == 200

    brought_back = await bring_back(client, third_token, hub_id)

    assert brought_back.status_code == 200, brought_back.text
    assert brought_back.json()["archived_at"] is None
    assert brought_back.json()["archived_by_name"] is None


async def test_the_hub_directory_names_who_archived_each_hub_and_when_and_nobody_for_the_others(
    client: AsyncClient,
):
    ctx = await _hub_of_another_system_administrator(client)
    hub_id, first_token, owner_token = ctx["hub_id"], ctx["first_token"], ctx["owner_token"]
    assert (await archive(client, owner_token, hub_id)).status_code == 200

    resp = await client.get("/admin/hubs", headers=auth_header(first_token))

    assert resp.status_code == 200, resp.text
    research, starter = resp.json()
    assert (research["name"], research["archived_at"], research["archived_by_name"]) == ("Research", NOW, "owner")
    assert (starter["archived_at"], starter["archived_by_name"]) == (None, None)
    # Still nothing of content or members.
    assert set(research) == set(starter) == {
        "id",
        "name",
        "description",
        "has_active_hub_administrator",
        "archived_at",
        "archived_by_name",
        "policy",
        "embedding_model",
    }


async def test_a_member_sees_in_their_list_of_hubs_and_in_the_hub_itself_since_when_it_is_archived(
    client: AsyncClient,
):
    ctx = await _hub_of_another_system_administrator(client)
    hub_id, first_token, owner_token = ctx["hub_id"], ctx["first_token"], ctx["owner_token"]
    viewer = await add_user(client, "viewer@example.com")
    await add_member(client, owner_token, hub_id, viewer["id"], "viewer")
    viewer_headers = auth_header(await login(client, "viewer@example.com"))

    async def as_the_viewer_sees_it() -> tuple[dict, dict]:
        listed = await client.get("/hubs", headers=viewer_headers)
        assert listed.status_code == 200, listed.text
        single = await client.get(f"/hubs/{hub_id}", headers=viewer_headers)
        assert single.status_code == 200, single.text
        (in_the_list,) = listed.json()
        return in_the_list, single.json()

    for shown in await as_the_viewer_sees_it():
        assert shown["archived_at"] is None

    assert (await archive(client, first_token, hub_id)).status_code == 200
    for shown in await as_the_viewer_sees_it():
        assert shown["archived_at"] == NOW
        # Who archived the hub is for the hub directory only.
        assert "archived_by_name" not in shown and "archived_by_id" not in shown

    assert (await bring_back(client, first_token, hub_id)).status_code == 200
    for shown in await as_the_viewer_sees_it():
        assert shown["archived_at"] is None
