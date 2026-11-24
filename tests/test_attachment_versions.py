"""Every attachment has attachment versions: uploading a name the page has adds one, and each member who
reads the page lists them and fetches any of them.
"""

import asyncio
from urllib.parse import unquote

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.api import add_system_administrator, run_the_worker, security_events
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
    """A hub with a hub administrator, an editor, a viewer and an outsider; the editor uploaded `file` to its page,
    and the worker has made it current."""
    ctx = await _setup_hub_with_members(client)
    pages_url = f"/hubs/{ctx['hub_id']}/pages"
    page = await client.post(pages_url, headers=auth_header(ctx["editor_token"]), json={"title": "Plans", "content": ""})
    assert page.status_code == 201, page.text
    attachments_url = f"{pages_url}/{page.json()['id']}/attachments"
    uploaded = await client.post(attachments_url, headers=auth_header(ctx["editor_token"]), files={"file": file})
    assert uploaded.status_code == 201, uploaded.text
    # Its first version is current, so that a viewer reads it too.
    await run_the_worker(client)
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
    # The upload answered before the worker made its version current.
    assert (ctx["uploaded"]["version_count"], ctx["uploaded"]["current_version_number"]) == (1, None)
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


PDF_2 = b"%PDF-1.4\n%quarterly report, corrected"


async def _upload(client: AsyncClient, ctx: dict, name: str, data: bytes, token: str = "editor_token"):
    return await client.post(
        ctx["attachments_url"], headers=auth_header(ctx[token]), files={"file": (name, data, "application/octet-stream")}
    )


async def test_the_same_name_uploaded_again_in_another_letter_case_adds_a_version_under_the_name_as_last_uploaded(
    client: AsyncClient,
):
    ctx = await _hub_with_an_attachment(client)
    headers = auth_header(ctx["viewer_token"])

    uploaded = await _upload(client, ctx, "Report.PDF", PDF_2)

    assert uploaded.status_code == 201, uploaded.text
    # The answer is the attachment as it now is: the version just created counted, the first still current.
    assert uploaded.json()["id"] == ctx["uploaded"]["id"]
    assert uploaded.json()["filename"] == "Report.PDF"
    assert (uploaded.json()["version_count"], uploaded.json()["current_version_number"]) == (2, 1)
    await run_the_worker(client)
    [entry] = (await client.get(ctx["attachments_url"], headers=headers)).json()
    assert (entry["id"], entry["filename"], entry["version_count"], entry["current_version_number"]) == (
        ctx["uploaded"]["id"], "Report.PDF", 2, 2
    )
    versions = (await client.get(f"{ctx['attachment_url']}/versions", headers=headers)).json()
    assert [(v["version_number"], v["file_size"], v["is_current"]) for v in versions] == [
        (2, len(PDF_2), True),
        (1, len(PDF), False),
    ]
    # The earlier version keeps its own bytes; the attachment's own route serves the current one.
    for number, data in ((1, PDF), (2, PDF_2)):
        fetched = await client.get(f"{ctx['attachment_url']}/versions/{number}/download", headers=headers)
        assert (fetched.status_code, fetched.content) == (200, data)
    current = await client.get(f"{ctx['attachment_url']}/download", headers=headers)
    assert current.content == PDF_2
    assert unquote(current.headers["content-disposition"].split("filename*=UTF-8''")[1]) == "Report.PDF"


async def test_a_name_with_another_extension_is_another_attachment(client: AsyncClient):
    ctx = await _hub_with_an_attachment(client)

    uploaded = await _upload(client, ctx, "report.txt", b"quarterly report")

    assert uploaded.status_code == 201, uploaded.text
    listed = (await client.get(ctx["attachments_url"], headers=auth_header(ctx["editor_token"]))).json()
    assert sorted((a["filename"], a["version_count"]) for a in listed) == [("report.pdf", 1), ("report.txt", 1)]


@pytest.mark.parametrize(
    "first, again",
    [
        ("report.pdf", "  report.pdf  "),
        # Full Unicode case folding: "ß" folds to "ss".
        ("Straße.pdf", "STRASSE.PDF"),
        ("ΣΟΦΙΑ.pdf", "σοφια.pdf"),
    ],
)
async def test_names_are_compared_trimmed_and_with_full_unicode_case_folding(client: AsyncClient, first, again):
    ctx = await _hub_with_an_attachment(client, (first, PDF, "application/pdf"))

    uploaded = await _upload(client, ctx, again, PDF_2)

    assert uploaded.status_code == 201, uploaded.text
    assert (uploaded.json()["id"], uploaded.json()["filename"]) == (ctx["uploaded"]["id"], again.strip())
    assert uploaded.json()["version_count"] == 2


def _hold_uploads_until_all_are_stored(storage: FakeStorageService, monkeypatch, uploads: int) -> None:
    """The next `uploads` uploads wait for each other once their bytes are stored, and go on together."""
    upload_file = storage.upload_file
    stored = 0
    all_stored = asyncio.Event()

    async def held(path: str, content: bytes) -> None:
        nonlocal stored
        await upload_file(path, content)
        stored += 1
        if stored == uploads:
            all_stored.set()
        await all_stored.wait()

    monkeypatch.setattr(storage, "upload_file", held)


@pytest.mark.parametrize("already_attached", [False, True])
async def test_two_uploads_of_one_name_arriving_together_end_as_two_versions_of_one_attachment(
    client: AsyncClient, fake_storage: FakeStorageService, monkeypatch, already_attached: bool
):
    ctx = await _hub_with_an_attachment(client, ("notes.txt", b"other file", "text/plain"))
    if already_attached:
        assert (await _upload(client, ctx, "report.pdf", PDF)).status_code == 201
    _hold_uploads_until_all_are_stored(fake_storage, monkeypatch, uploads=2)

    # Both are awaited to the end, so that one failing leaves no request behind.
    first, second = await asyncio.gather(
        _upload(client, ctx, "report.pdf", b"%PDF-1.4\n%first"),
        _upload(client, ctx, "Report.pdf", b"%PDF-1.4\n%second"),
        return_exceptions=True,
    )

    assert not isinstance(first, BaseException) and not isinstance(second, BaseException), (first, second)
    assert (first.status_code, second.status_code) == (201, 201), (first.text, second.text)
    assert first.json()["id"] == second.json()["id"]
    listed = (await client.get(ctx["attachments_url"], headers=auth_header(ctx["editor_token"]))).json()
    assert sorted(a["filename"].casefold() for a in listed) == ["notes.txt", "report.pdf"]
    versions = (await client.get(f"{ctx['attachments_url']}/{first.json()['id']}/versions", headers=auth_header(ctx["editor_token"]))).json()
    numbers = [1, 2, 3] if already_attached else [1, 2]
    assert sorted(v["version_number"] for v in versions) == numbers
    # Each answer counts the versions up to the one it created.
    assert sorted((first.json()["version_count"], second.json()["version_count"])) == numbers[-2:]


def _answer_only_once_both_are_committed(monkeypatch) -> None:
    """Of the next two commits, the first returns only once the second is done, as an upload slow to answer."""
    commit = AsyncSession.commit
    committed = 0
    both = asyncio.Event()

    async def held(self: AsyncSession) -> None:
        nonlocal committed
        await commit(self)
        committed += 1
        if committed == 2:
            both.set()
        await both.wait()

    monkeypatch.setattr(AsyncSession, "commit", held)


@pytest.mark.parametrize("already_attached", [False, True])
async def test_each_of_two_uploads_arriving_together_answers_the_number_of_the_version_it_created(
    client: AsyncClient, fake_storage: FakeStorageService, monkeypatch, already_attached: bool
):
    ctx = await _hub_with_an_attachment(client, ("notes.txt", b"other file", "text/plain"))
    if already_attached:
        assert (await _upload(client, ctx, "report.pdf", PDF)).status_code == 201
    _hold_uploads_until_all_are_stored(fake_storage, monkeypatch, uploads=2)
    _answer_only_once_both_are_committed(monkeypatch)
    sent = {"first": b"%PDF-1.4\n%first", "second": b"%PDF-1.4\n%second"}

    answers = await asyncio.gather(
        *(_upload(client, ctx, "report.pdf", data) for data in sent.values()), return_exceptions=True
    )

    monkeypatch.undo()
    assert all(not isinstance(a, BaseException) and a.status_code == 201 for a in answers), answers
    # An answer counts every version, so its count is the number of the version it created.
    numbers = [answer.json()["version_count"] for answer in answers]
    assert sorted(numbers) == ([2, 3] if already_attached else [1, 2])
    # The version an answer names holds the bytes that upload sent.
    attachment_url = f"{ctx['attachments_url']}/{answers[0].json()['id']}"
    for number, data in zip(numbers, sent.values()):
        fetched = await client.get(f"{attachment_url}/versions/{number}/download", headers=auth_header(ctx["editor_token"]))
        assert fetched.content == data


async def test_the_attachments_own_route_shows_the_current_version_of_an_image_inline_with_an_etag_that_changes(
    client: AsyncClient,
):
    ctx = await _hub_with_an_attachment(client, ("chart.png", PNG, "image/png"))
    headers = auth_header(ctx["viewer_token"])
    before = await client.get(f"{ctx['attachment_url']}/download", headers=headers)
    png_2 = PNG + b"\x01"

    assert (await _upload(client, ctx, "chart.png", png_2)).status_code == 201
    after = await client.get(f"{ctx['attachment_url']}/download", headers=headers)
    kept_copy = await client.get(
        f"{ctx['attachment_url']}/download", headers={**headers, "If-None-Match": before.headers["etag"]}
    )

    assert (after.status_code, after.content) == (200, png_2)
    assert after.headers["content-disposition"].startswith("inline;")
    assert after.headers["etag"] != before.headers["etag"]
    # A browser holding the earlier version's image is sent the current one.
    assert (kept_copy.status_code, kept_copy.content) == (200, png_2)


@pytest.mark.parametrize("who, archived", [("viewer_token", False), ("editor_token", True)])
async def test_adding_a_version_is_refused_to_a_viewer_and_in_an_archived_hub(
    client: AsyncClient, who: str, archived: bool
):
    ctx = await _hub_with_an_attachment(client)
    if archived:
        assert (await archive(client, ctx["admin_token"], ctx["hub_id"])).status_code == 200

    refused = await _upload(client, ctx, "report.pdf", PDF_2, token=who)

    assert (refused.status_code, refused.json()["detail"]) == (
        403, "Hub is read-only" if archived else "Insufficient hub role"
    )
    versions = (await client.get(f"{ctx['attachment_url']}/versions", headers=auth_header(ctx["viewer_token"]))).json()
    assert [v["version_number"] for v in versions] == [1]
    fetched = await client.get(f"{ctx['attachment_url']}/download", headers=auth_header(ctx["viewer_token"]))
    assert fetched.content == PDF


# ---------- a download is a security event; an image shown in a page is not (SR-14) ----------


async def test_a_document_downloaded_is_one_attachment_downloaded_event_naming_who_the_version_and_the_hub(
    client: AsyncClient,
):
    ctx = await _hub_with_an_attachment(client)
    assert (await _upload(client, ctx, "report.pdf", PDF_2)).status_code == 201
    await run_the_worker(client)
    versions = (await client.get(f"{ctx['attachment_url']}/versions", headers=auth_header(ctx["editor_token"]))).json()
    id_of = {version["version_number"]: version["id"] for version in versions}
    page_id, attachment_id = ctx["attachment_url"].split("/")[4], ctx["uploaded"]["id"]

    # The attachment's own route serves the current version, the second; the version's route the one asked.
    assert (await client.get(f"{ctx['attachment_url']}/download", headers=auth_header(ctx["viewer_token"]))).status_code == 200
    assert (
        await client.get(f"{ctx['attachment_url']}/versions/1/download", headers=auth_header(ctx["editor_token"]))
    ).status_code == 200

    events = await security_events(client, type="attachment_downloaded")
    assert [
        (e["actor"]["email"], e["hub"]["id"], e["object_type"], e["object_id"], e["outcome"], e["details"]) for e in events
    ] == [
        (
            "editor@example.com",
            ctx["hub_id"],
            "attachment_version",
            id_of[1],
            "success",
            {"version_number": 1, "page_id": page_id, "attachment_id": attachment_id},
        ),
        (
            "viewer@example.com",
            ctx["hub_id"],
            "attachment_version",
            id_of[2],
            "success",
            {"version_number": 2, "page_id": page_id, "attachment_id": attachment_id},
        ),
    ]
    assert all(e["source_address"] for e in events)
    assert "report" not in str(events)


async def test_an_image_shown_in_a_page_is_no_event_and_a_version_of_it_downloaded_is_one(client: AsyncClient):
    ctx = await _hub_with_an_attachment(client, ("chart.png", PNG, "image/png"))
    headers = auth_header(ctx["viewer_token"])

    shown = await client.get(f"{ctx['attachment_url']}/download", headers=headers)
    kept_copy = await client.get(f"{ctx['attachment_url']}/download", headers={**headers, "If-None-Match": shown.headers["etag"]})

    assert (shown.status_code, kept_copy.status_code) == (200, 304)
    assert await security_events(client, type="attachment_downloaded") == []

    version = await client.get(f"{ctx['attachment_url']}/versions/1/download", headers=headers)

    assert version.headers["content-disposition"].startswith("attachment;")
    [event] = await security_events(client, type="attachment_downloaded")
    assert (event["actor"]["email"], event["details"]["version_number"]) == ("viewer@example.com", 1)


async def test_a_download_refused_or_of_nothing_there_is_no_attachment_downloaded_event(client: AsyncClient):
    ctx = await _hub_with_an_attachment(client)

    refused = await client.get(f"{ctx['attachment_url']}/download", headers=auth_header(ctx["outsider_token"]))
    missing = await client.get(f"{ctx['attachment_url']}/versions/7/download", headers=auth_header(ctx["viewer_token"]))

    assert (refused.status_code, missing.status_code) == (403, 404)
    assert await security_events(client, type="attachment_downloaded") == []
