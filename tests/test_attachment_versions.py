"""Every attachment has attachment versions: each member who reads the page lists them and fetches any of them.

Until uploading the same name adds a version, every upload is a new attachment with version 1.
"""

from urllib.parse import unquote

import pytest
from httpx import AsyncClient

from tests.api import add_system_administrator
from tests.fakes import FakeStorageService
from tests.hubs import hub_roles, remove_member
from tests.test_archiving_hubs import archive
from tests.test_auth_hubs_pages import (  # noqa: F401  (client and fake_storage are fixtures)
    _setup_hub_with_members,
    auth_header,
    client,
    fake_storage,
    login,
)

PDF = b"%PDF-1.4\n%quarterly report"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


async def _hub_with_an_attachment(client: AsyncClient, file=("report.pdf", PDF, "application/pdf")) -> dict:
    """A hub with a hub administrator, an editor, a viewer and an outsider; the editor uploaded `file` to its page."""
    ctx = await _setup_hub_with_members(client)
    pages_url = f"/hubs/{ctx['hub_id']}/pages"
    page = await client.post(pages_url, headers=auth_header(ctx["editor_token"]), json={"title": "Plans", "content": ""})
    assert page.status_code == 201, page.text
    attachments_url = f"{pages_url}/{page.json()['id']}/attachments"
    uploaded = await client.post(attachments_url, headers=auth_header(ctx["editor_token"]), files={"file": file})
    assert uploaded.status_code == 201, uploaded.text
    return {
        **ctx,
        "attachments_url": attachments_url,
        "attachment_url": f"{attachments_url}/{uploaded.json()['id']}",
        "uploaded": uploaded.json(),
    }


async def test_an_uploaded_attachment_has_one_version_which_is_current(client: AsyncClient):
    ctx = await _hub_with_an_attachment(client)
    headers = auth_header(ctx["viewer_token"])

    listed = await client.get(ctx["attachments_url"], headers=headers)
    versions = await client.get(f"{ctx['attachment_url']}/versions", headers=headers)

    assert listed.status_code == 200, listed.text
    [entry] = listed.json()
    assert (entry["filename"], entry["file_size"], entry["content_type"]) == ("report.pdf", len(PDF), "application/pdf")
    assert (entry["version_count"], entry["current_version_number"]) == (1, 1)
    assert (ctx["uploaded"]["version_count"], ctx["uploaded"]["current_version_number"]) == (1, 1)
    assert versions.status_code == 200, versions.text
    [version] = versions.json()
    assert version["version_number"] == 1
    assert version["file_size"] == len(PDF)
    # The editor's display name: their name, as the hub's other lists show it.
    assert version["uploaded_by_name"] == "editor"
    assert version["created_at"] == entry["created_at"]
    assert version["is_current"] is True


@pytest.mark.parametrize(
    "file, downloaded_as",
    [
        (("report.pdf", PDF, "application/pdf"), "report (version 1).pdf"),
        # An image too: only the attachment's own route shows an image inline.
        (("chart.png", PNG, "image/png"), "chart (version 1).png"),
    ],
)
async def test_a_version_arrives_as_a_download_under_a_name_that_carries_its_number(
    client: AsyncClient, file, downloaded_as: str
):
    ctx = await _hub_with_an_attachment(client, file)

    fetched = await client.get(f"{ctx['attachment_url']}/versions/1/download", headers=auth_header(ctx["viewer_token"]))

    assert fetched.status_code == 200, fetched.text
    assert fetched.content == file[1]
    assert fetched.headers["content-type"] == file[2]
    assert fetched.headers["content-disposition"].startswith("attachment;")
    assert unquote(fetched.headers["content-disposition"].split("filename*=UTF-8''")[1]) == downloaded_as
    assert fetched.headers["cache-control"] == "private, no-store"
    assert fetched.headers["content-security-policy"] == "sandbox; default-src 'none'"
    assert fetched.headers["x-content-type-options"] == "nosniff"
    assert "etag" not in fetched.headers


async def test_a_version_the_attachment_does_not_have_is_not_found(client: AsyncClient):
    ctx = await _hub_with_an_attachment(client)

    fetched = await client.get(f"{ctx['attachment_url']}/versions/2/download", headers=auth_header(ctx["editor_token"]))

    assert (fetched.status_code, fetched.json()["detail"]) == (404, "Attachment version not found")


def _version_routes(ctx: dict) -> dict[str, str]:
    return {
        "the list of versions": f"{ctx['attachment_url']}/versions",
        "the bytes of a version": f"{ctx['attachment_url']}/versions/1/download",
    }


@pytest.mark.parametrize("hub_role", ["admin", "editor", "viewer"])
async def test_every_member_who_reads_the_page_lists_the_versions_and_fetches_their_bytes(
    client: AsyncClient, hub_role: str
):
    ctx = await _hub_with_an_attachment(client)
    headers = auth_header(ctx[f"{hub_role}_token"])

    answers = {name: await client.get(url, headers=headers) for name, url in _version_routes(ctx).items()}

    assert {name: r.status_code for name, r in answers.items()} == {name: 200 for name in answers}
    assert answers["the bytes of a version"].content == PDF


async def test_the_versions_are_closed_to_whoever_is_not_a_member_a_system_administrator_included(
    client: AsyncClient,
):
    ctx = await _hub_with_an_attachment(client)
    await add_system_administrator(client, "sysadmin@example.com")
    outsiders = {
        "someone who is not a member": auth_header(ctx["outsider_token"]),
        "a system administrator who is not a member": auth_header(await login(client, "sysadmin@example.com")),
    }

    for name, url in _version_routes(ctx).items():
        for who, headers in outsiders.items():
            refused = await client.get(url, headers=headers)
            assert (refused.status_code, refused.json()["detail"]) == (403, "Hub access required"), f"{who}, {name}"
            assert PDF not in refused.content
        unsigned = await client.get(url)
        assert unsigned.status_code == 401, f"no session, {name}"
        assert PDF not in unsigned.content


async def test_a_removed_member_gets_no_version_on_their_very_next_request(client: AsyncClient):
    ctx = await _hub_with_an_attachment(client)
    viewer_headers = auth_header(ctx["viewer_token"])
    for url in _version_routes(ctx).values():
        assert (await client.get(url, headers=viewer_headers)).status_code == 200
    viewer_id = next(user_id for user_id, role in (await hub_roles(client, ctx["admin_token"], ctx["hub_id"])).items() if role == "viewer")

    assert (await remove_member(client, ctx["admin_token"], ctx["hub_id"], viewer_id)).status_code == 204

    for name, url in _version_routes(ctx).items():
        refused = await client.get(url, headers=viewer_headers)
        assert refused.status_code == 403, name
        assert PDF not in refused.content


@pytest.mark.parametrize("hub_role", ["admin", "editor", "viewer"])
async def test_in_an_archived_hub_the_versions_are_listed_and_fetched_as_before(client: AsyncClient, hub_role: str):
    ctx = await _hub_with_an_attachment(client)
    headers = auth_header(ctx[f"{hub_role}_token"])

    async def answers() -> dict[str, tuple[int, bytes]]:
        answered = {}
        for name, url in _version_routes(ctx).items():
            resp = await client.get(url, headers=headers)
            answered[name] = (resp.status_code, resp.content)
        return answered

    before = await answers()
    assert (await archive(client, ctx["admin_token"], ctx["hub_id"])).status_code == 200

    assert await answers() == before
    assert before["the bytes of a version"] == (200, PDF)


async def test_deleting_an_attachment_takes_its_versions_and_their_bytes_and_no_route_deletes_one_version(
    client: AsyncClient, fake_storage: FakeStorageService
):
    ctx = await _hub_with_an_attachment(client)
    headers = auth_header(ctx["editor_token"])
    assert fake_storage.paths != []

    no_route = await client.delete(f"{ctx['attachment_url']}/versions/1", headers=headers)
    deleted = await client.delete(ctx["attachment_url"], headers=headers)

    assert no_route.status_code in (404, 405), no_route.text
    assert deleted.status_code == 204, deleted.text
    for name, url in _version_routes(ctx).items():
        gone = await client.get(url, headers=headers)
        assert (gone.status_code, gone.json()["detail"]) == (404, "Attachment not found"), name
    assert fake_storage.paths == []


async def test_until_a_name_can_take_a_new_version_an_upload_of_a_name_the_page_has_is_an_attachment_with_a_number(
    client: AsyncClient,
):
    ctx = await _hub_with_an_attachment(client)
    headers = auth_header(ctx["editor_token"])

    names = []
    for file in (("Report.PDF", PDF, "application/pdf"), ("report.pdf", PDF, "application/pdf"), ("report.txt", b"text", "text/plain")):
        uploaded = await client.post(ctx["attachments_url"], headers=headers, files={"file": file})
        assert uploaded.status_code == 201, uploaded.text
        names.append(uploaded.json()["filename"])

    # Another extension is another name.
    assert names == ["Report (2).PDF", "report (3).pdf", "report.txt"]
    listed = await client.get(ctx["attachments_url"], headers=headers)
    assert [(a["version_count"], a["current_version_number"]) for a in listed.json()] == [(1, 1)] * 4
