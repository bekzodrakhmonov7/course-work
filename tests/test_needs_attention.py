"""A hub administrator has a "needs attention" list of the hub's failed versions, and may take one off it (FR-08).

Pages and files are saved over HTTP by an editor and the list is read by the hub's
hub administrator; the worker is the wiki's second process, which the test steps
itself. The extractor is a fake the test makes fail, and the clock is the one the
test moves.
"""

from tests.api import WikiClient, add_user, auth_header, login, run_the_worker, time_passes, wiki_client
from tests.fakes import FakeExtractor
from tests.hubs import HubOverHttp, archive_and_bring_back, hub_with_editor
from tests.indexing import OOLONG_PDF

READS_UNREADABLE_FILE = (
    "The file could not be read. It may be damaged or protected by a password: "
    "upload a copy that opens on your computer as a new version."
)
READS_UNREADABLE_TEXT = (
    "The text of this version could not be read. Save the page again, "
    "and if it fails again, tell a system administrator."
)


async def _list(hub: HubOverHttp, headers: dict | None = None) -> list[dict]:
    listed = await hub.client.get(f"/hubs/{hub.id}/needs-attention", headers=headers or hub.admin)
    assert listed.status_code == 200, listed.text
    return listed.json()


async def _take_off(hub: HubOverHttp, version_id: str, headers: dict | None = None):
    return await hub.client.delete(f"/hubs/{hub.id}/needs-attention/{version_id}", headers=headers or hub.admin)


def _on_the_list(entries: list[dict]) -> list[tuple[str | None, int]]:
    """Each entry as its attachment's name (None for a page version) and its version number."""
    return [(entry["attachment_name"], entry["version_number"]) for entry in entries]


async def _a_page_with_a_failed_save_and_a_failed_upload(client: WikiClient, hub: HubOverHttp, extractor: FakeExtractor):
    """A page whose second version and the first version of whose attachment `report.pdf` failed."""
    page_id = await hub.create("oolong")
    await run_the_worker(client)
    extractor.fail = True
    await hub.save(page_id, "sencha")
    report = await hub.upload(page_id, "report.pdf", OOLONG_PDF)
    await run_the_worker(client)
    extractor.fail = False
    return page_id, report


async def test_a_failed_page_save_and_a_failed_upload_are_on_the_list_with_their_facts(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        page_id = await hub.create("oolong")
        await run_the_worker(client)
        # A version that waits and one that is done are not on the list.
        await hub.save(page_id, "darjeeling")
        assert await _list(hub) == []
        await run_the_worker(client)

        extractor.fail = True
        await hub.save(page_id, "sencha")
        report = await hub.upload(page_id, "report.pdf", OOLONG_PDF)
        await run_the_worker(client)

        [failed_page_version, *_] = await hub.versions(page_id, hub.editor)
        [failed_attachment_version] = await hub.attachment_versions(page_id, report["id"], hub.editor)
        editor = (await client.get("/auth/me", headers=hub.editor)).json()
        saved_by = {"id": editor["id"], "email": editor["email"], "full_name": editor["full_name"]}
        page = {"page_id": page_id, "page_title": "Notes"}
        listed = await _list(hub)
        # Each entry is named by the id of its version, which taking it off the list uses.
        assert listed[1].pop("version_id") == failed_page_version["id"]
        assert isinstance(listed[0].pop("version_id"), str)
        # Newest saved first.
        assert listed == [
            {
                **page,
                "version_number": 1,
                "attachment_id": report["id"],
                "attachment_name": "report.pdf",
                "saved_by": saved_by,
                "saved_at": failed_attachment_version["created_at"],
                "state": "failed",
                "reason": READS_UNREADABLE_FILE,
                "fragments": [],
            },
            {
                **page,
                "version_number": 3,
                "attachment_id": None,
                "attachment_name": None,
                "saved_by": saved_by,
                "saved_at": failed_page_version["created_at"],
                "state": "failed",
                "reason": READS_UNREADABLE_TEXT,
                "fragments": [],
            },
        ]


async def test_a_failed_version_overtaken_by_a_newer_save_leaves_the_list(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        page_id, report = await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)
        assert set(_on_the_list(await _list(hub))) == {(None, 2), ("report.pdf", 1)}

        # Newer versions, still waiting, overtake both.
        await hub.save(page_id, "assam")
        await hub.upload(page_id, "report.pdf", OOLONG_PDF + b"|assam")
        assert await _list(hub) == []
        await run_the_worker(client)
        assert await _list(hub) == []


async def test_a_version_tried_again_leaves_the_list_when_it_becomes_current_and_is_on_it_when_it_fails_again(
    sessions,
):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        page_id, report = await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)
        failed_page_version = (await hub.versions(page_id, hub.editor))[0]
        page_try_again = f"/hubs/{hub.id}/pages/{page_id}/versions/{failed_page_version['id']}/try-again"
        [failed_attachment_version] = await hub.attachment_versions(page_id, report["id"], hub.editor)
        attachment_try_again = (
            f"{hub.attachments_url(page_id)}/{report['id']}/versions/{failed_attachment_version['id']}/try-again"
        )

        # Still unreadable: both fail again and are on the list again.
        extractor.fail = True
        for url in (page_try_again, attachment_try_again):
            assert (await client.post(url, headers=hub.admin)).status_code == 200
        await run_the_worker(client)
        assert set(_on_the_list(await _list(hub))) == {(None, 2), ("report.pdf", 1)}

        # Readable now: both become current and leave the list.
        extractor.fail = False
        for url in (page_try_again, attachment_try_again):
            assert (await client.post(url, headers=hub.editor)).status_code == 200
        await run_the_worker(client)
        assert await _list(hub) == []


async def test_a_version_taken_off_the_list_stays_failed_and_does_not_return_on_its_own(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        page_id, report = await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)

        for entry in await _list(hub):
            taken_off = await _take_off(hub, entry["version_id"])
            assert taken_off.status_code == 204, taken_off.text

        assert await _list(hub) == []
        # Its index status stays failed, for the page's header and beside the attachment.
        assert await hub.states(page_id, hub.editor) == [(2, "failed"), (1, "done")]
        assert (await hub.page(page_id, hub.editor))["index_status"]["state"] == "failed"
        assert [a["index_status"]["state"] for a in await hub.attachments(page_id, hub.admin)] == ["failed"]
        # Time passes and the worker runs: nothing brings it back.
        await time_passes(client, hours=24)
        await run_the_worker(client)
        assert await _list(hub) == []

        # Tried again, it fails again, and is on the list again.
        extractor.fail = True
        failed_page_version = (await hub.versions(page_id, hub.editor))[0]
        tried = await client.post(
            f"/hubs/{hub.id}/pages/{page_id}/versions/{failed_page_version['id']}/try-again", headers=hub.editor
        )
        assert tried.status_code == 200, tried.text
        await run_the_worker(client)
        assert _on_the_list(await _list(hub)) == [(None, 2)]


async def test_a_version_taken_off_the_list_is_failed_not_delayed_so_the_indexing_overview_and_hurrying_leave_it(
    sessions,
):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        page_id, _ = await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)
        for entry in await _list(hub):
            assert (await _take_off(hub, entry["version_id"])).status_code == 204

        # The hub administrator here is the first system administrator, who reads the overview.
        overview = (await client.get("/admin/indexing", headers=hub.admin)).json()
        [tea] = [entry for entry in overview["hubs"] if entry["id"] == hub.id]
        assert (tea["waiting"], tea["delayed"], tea["delay_reasons"]) == (0, 0, [])
        hurried = await client.post("/admin/indexing/hurry", headers=hub.admin)
        assert (hurried.status_code, hurried.json()) == (200, {"hurried": 0})
        await run_the_worker(client)

        page_status = (await hub.page(page_id, hub.editor))["index_status"]
        [attachment] = await hub.attachments(page_id, hub.admin)
        for status in (page_status, attachment["index_status"]):
            assert (status["state"], status["delayed"]) == ("failed", False)
        assert await _list(hub) == []


async def test_only_a_version_on_the_list_is_taken_off_it(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        page_id, _ = await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)
        [failed, done] = await hub.versions(page_id, hub.editor)
        assert (await _take_off(hub, failed["id"])).status_code == 204

        for version_id in (failed["id"], done["id"]):
            refused = await _take_off(hub, version_id)
            assert (refused.status_code, refused.json()["detail"]) == (404, "This version is not on the list.")
        assert _on_the_list(await _list(hub)) == [("report.pdf", 1)]


async def test_the_list_and_taking_off_it_are_refused_to_editors_viewers_and_non_members(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)
        [entry, *_] = await _list(hub)
        await add_user(client, "stranger@example.com")
        stranger = auth_header(await login(client, "stranger@example.com"))

        for headers in (hub.editor, hub.viewer, stranger):
            refused = await client.get(f"/hubs/{hub.id}/needs-attention", headers=headers)
            assert refused.status_code == 403, refused.text
            refused = await _take_off(hub, entry["version_id"], headers)
            assert refused.status_code == 403, refused.text
        assert len(await _list(hub)) == 2


async def test_the_list_stays_readable_in_an_archived_hub_where_nothing_is_taken_off_it(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)

        async def while_archived() -> None:
            entries = await _list(hub)
            assert len(entries) == 2
            refused = await _take_off(hub, entries[0]["version_id"])
            assert refused.status_code == 403, refused.text

        await archive_and_bring_back(hub, while_archived)


async def test_a_failed_version_of_a_deleted_page_is_not_on_the_list(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        page_id, _ = await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)

        deleted = await client.delete(f"/hubs/{hub.id}/pages/{page_id}", headers=hub.editor)
        assert deleted.status_code == 204, deleted.text

        assert await _list(hub) == []


async def test_nobody_is_sent_email_of_a_failed_version(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await hub_with_editor(client)
        sent_before = len(client.mailer.sent)
        await _a_page_with_a_failed_save_and_a_failed_upload(client, hub, extractor)
        [entry, *_] = await _list(hub)
        assert (await _take_off(hub, entry["version_id"])).status_code == 204

        assert len(client.mailer.sent) == sent_before
