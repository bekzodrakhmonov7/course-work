"""An archived hub is read-only: nobody changes its pages or attachments, every member still reads them.

Who may read it is still decided by its hub administrators, and bringing the hub back lifts the refusal.
"""

import pytest
from httpx import AsyncClient, Response

from tests.api import add_user, run_the_worker
from tests.hubs import add_member, assign_member, create_hub, hub_roles, remove_member
from tests.test_archiving_hubs import archive, bring_back
from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    _setup_hub_with_members,
    auth_header,
    client,
    fake_storage,
    login,
)
from tests.test_hub_directory import hub_directory
from tests.test_naming_a_hub_administrator import (
    _hub_without_an_active_hub_administrator,
    name_hub_administrator,
)

PDF = b"%PDF-1.4\n%notes"


async def _hub_with_content(client: AsyncClient) -> dict:
    """A hub with a hub administrator (a system administrator too), an editor, a viewer and an outsider.

    It holds a page "Doc" in two versions with an attachment, and a page "Other", all indexed.
    """
    ctx = await _setup_hub_with_members(client)
    hub_id, headers = ctx["hub_id"], auth_header(ctx["editor_token"])
    pages_url = f"/hubs/{hub_id}/pages"
    doc = await client.post(pages_url, headers=headers, json={"title": "Doc", "content": "original"})
    assert doc.status_code == 201, doc.text
    page_url = f"{pages_url}/{doc.json()['id']}"
    saved = await client.patch(page_url, headers=headers, json={"title": "Doc", "content": "second"})
    assert saved.status_code == 200, saved.text
    other = await client.post(pages_url, headers=headers, json={"title": "Other", "content": ""})
    assert other.status_code == 201, other.text
    versions = await client.get(f"{page_url}/versions", headers=headers)
    first_version = next(v for v in versions.json() if v["version_number"] == 1)
    uploaded = await client.post(
        f"{page_url}/attachments", headers=headers, files={"file": ("notes.pdf", PDF, "application/pdf")}
    )
    assert uploaded.status_code == 201, uploaded.text
    # Its pages and its attachment are current, so that a viewer reads them too.
    await run_the_worker(client)
    return {
        **ctx,
        "pages_url": pages_url,
        "page_url": page_url,
        "other_id": other.json()["id"],
        "first_version_id": first_version["id"],
        "attachment_url": f"{page_url}/attachments/{uploaded.json()['id']}",
    }


def _changes(client: AsyncClient, ctx: dict, headers: dict) -> dict:
    """Every change of a page or an attachment, by name, as a request not yet sent."""
    page_url = ctx["page_url"]
    return {
        "creating a page": lambda: client.post(ctx["pages_url"], headers=headers, json={"title": "New", "content": ""}),
        "saving a page": lambda: client.patch(page_url, headers=headers, json={"content": "third"}),
        "renaming a page": lambda: client.patch(page_url, headers=headers, json={"title": "Renamed"}),
        "moving a page": lambda: client.patch(page_url, headers=headers, json={"parent_id": ctx["other_id"]}),
        "restoring a version": lambda: client.post(
            f"{page_url}/versions/{ctx['first_version_id']}/restore", headers=headers
        ),
        "deleting a page": lambda: client.delete(page_url, headers=headers),
        "uploading an attachment": lambda: client.post(
            f"{page_url}/attachments", headers=headers, files={"file": ("more.pdf", PDF, "application/pdf")}
        ),
        "deleting an attachment": lambda: client.delete(ctx["attachment_url"], headers=headers),
    }


async def _readings(client: AsyncClient, ctx: dict, headers: dict) -> dict[str, tuple]:
    """What each reading route answers: the pages, one page, its versions, its attachments and their bytes."""
    page_url = ctx["page_url"]
    answers = {}
    for name, url in {
        "pages": ctx["pages_url"],
        "page": page_url,
        "versions": f"{page_url}/versions",
        "attachments": f"{page_url}/attachments",
    }.items():
        resp = await client.get(url, headers=headers)
        answers[name] = (resp.status_code, resp.json())
    resp = await client.get(f"{ctx['attachment_url']}/download", headers=headers)
    answers["bytes"] = (resp.status_code, resp.content)
    return answers


def _is_read_only(resp: Response) -> bool:
    return resp.status_code == 403 and resp.json()["detail"] == "Hub is read-only"


@pytest.mark.parametrize("hub_role", ["editor", "admin"])
async def test_every_change_of_a_page_or_an_attachment_is_refused_in_an_archived_hub(
    client: AsyncClient, hub_role: str
):
    ctx = await _hub_with_content(client)
    headers = auth_header(ctx[f"{hub_role}_token"])
    before = await _readings(client, ctx, headers)
    assert (await archive(client, ctx["admin_token"], ctx["hub_id"])).status_code == 200

    for name, change in _changes(client, ctx, headers).items():
        refused = await change()
        assert _is_read_only(refused), f"{name}: {refused.status_code} {refused.text}"

    # Nothing was changed on the way to the refusal.
    assert await _readings(client, ctx, headers) == before


async def test_a_viewer_and_someone_who_is_not_a_member_are_refused_in_an_archived_hub_as_in_any_hub(
    client: AsyncClient,
):
    ctx = await _hub_with_content(client)
    assert (await archive(client, ctx["admin_token"], ctx["hub_id"])).status_code == 200

    for who, detail in (("viewer", "Insufficient hub role"), ("outsider", "Hub access required")):
        for name, change in _changes(client, ctx, auth_header(ctx[f"{who}_token"])).items():
            refused = await change()
            assert (refused.status_code, refused.json()["detail"]) == (403, detail), f"{who}, {name}: {refused.text}"


@pytest.mark.parametrize("hub_role", ["admin", "editor", "viewer"])
async def test_a_member_reads_pages_versions_attachments_and_their_bytes_in_an_archived_hub_as_before(
    client: AsyncClient, hub_role: str
):
    ctx = await _hub_with_content(client)
    headers = auth_header(ctx[f"{hub_role}_token"])
    before = await _readings(client, ctx, headers)
    assert [status for status, _ in before.values()] == [200] * 5
    assert before["bytes"][1] == PDF

    assert (await archive(client, ctx["admin_token"], ctx["hub_id"])).status_code == 200

    assert await _readings(client, ctx, headers) == before
    # And it stays closed to someone who is not a member.
    outside = await _readings(client, ctx, auth_header(ctx["outsider_token"]))
    assert [status for status, _ in outside.values()] == [403] * 5


async def test_a_hub_administrator_adds_and_removes_members_and_changes_hub_roles_in_an_archived_hub(
    client: AsyncClient,
):
    ctx = await _hub_with_content(client)
    hub_id, token = ctx["hub_id"], ctx["admin_token"]
    roles_before = await hub_roles(client, token, hub_id)
    editor_id = next(user_id for user_id, role in roles_before.items() if role == "editor")
    viewer_id = next(user_id for user_id, role in roles_before.items() if role == "viewer")
    admin_id = next(user_id for user_id, role in roles_before.items() if role == "admin")
    newcomer = await add_user(client, "newcomer@example.com")
    assert (await archive(client, token, hub_id)).status_code == 200

    await add_member(client, token, hub_id, newcomer["id"], "viewer")
    await add_member(client, token, hub_id, editor_id, "viewer")
    removed = await remove_member(client, token, hub_id, viewer_id)

    assert removed.status_code == 204, removed.text
    assert await hub_roles(client, token, hub_id) == {admin_id: "admin", editor_id: "viewer", newcomer["id"]: "viewer"}
    # The newcomer reads the record; the removed member no longer does.
    newcomer_headers = auth_header(await login(client, "newcomer@example.com"))
    assert (await client.get(ctx["page_url"], headers=newcomer_headers)).status_code == 200
    assert (await client.get(ctx["page_url"], headers=auth_header(ctx["viewer_token"]))).status_code == 403


async def test_the_last_active_hub_administrator_of_an_archived_hub_stays_one(client: AsyncClient):
    ctx = await _hub_with_content(client)
    hub_id, token = ctx["hub_id"], ctx["admin_token"]
    roles = await hub_roles(client, token, hub_id)
    admin_id = next(user_id for user_id, role in roles.items() if role == "admin")
    assert (await archive(client, token, hub_id)).status_code == 200

    demoted = await assign_member(client, token, hub_id, admin_id, "editor")
    removed = await remove_member(client, token, hub_id, admin_id)

    for refused in (demoted, removed):
        assert refused.status_code == 400, refused.text
        assert "last active hub administrator" in refused.json()["detail"]
    assert await hub_roles(client, token, hub_id) == roles


async def test_a_system_administrator_names_a_hub_administrator_for_an_archived_hub_that_has_no_active_one(
    client: AsyncClient,
):
    ctx = await _hub_without_an_active_hub_administrator(client)
    hub_id, first_token = ctx["hub_id"], ctx["first_token"]
    heir = await add_user(client, "heir@example.com")
    assert (await archive(client, first_token, hub_id)).status_code == 200

    named = await name_hub_administrator(client, first_token, hub_id, heir["id"])

    assert named.status_code == 200, named.text
    entry = (await hub_directory(client, first_token))["Abandoned"]
    assert entry["has_active_hub_administrator"] is True
    assert entry["archived_at"] is not None
    # The named hub administrator decides who reads the archived hub.
    heir_token = await login(client, "heir@example.com")
    reader = await add_user(client, "reader@example.com")
    await add_member(client, heir_token, hub_id, reader["id"], "viewer")
    assert (await hub_roles(client, heir_token, hub_id))[reader["id"]] == "viewer"


async def test_once_the_hub_is_brought_back_a_page_is_saved_and_an_attachment_uploaded_again(client: AsyncClient):
    ctx = await _hub_with_content(client)
    hub_id, headers = ctx["hub_id"], auth_header(ctx["editor_token"])
    assert (await archive(client, ctx["admin_token"], hub_id)).status_code == 200
    assert _is_read_only(await _changes(client, ctx, headers)["saving a page"]())

    assert (await bring_back(client, ctx["admin_token"], hub_id)).status_code == 200

    # The move goes last: a page that has moved under "Other" is deleted with it.
    changes = _changes(client, ctx, headers)
    for name in (
        "creating a page",
        "saving a page",
        "renaming a page",
        "restoring a version",
        "uploading an attachment",
        "deleting an attachment",
        "moving a page",
        "deleting a page",
    ):
        accepted = await changes[name]()
        assert accepted.status_code in (200, 201, 204), f"{name}: {accepted.status_code} {accepted.text}"
