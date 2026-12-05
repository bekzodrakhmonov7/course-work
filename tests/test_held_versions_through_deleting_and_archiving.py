"""A held version stays held through deleting its page, archiving its hub and bringing either back (FR-08, docs/adr/0013,
GLOSSARY "Flagged version").

Pages and files are saved, deleted, restored and their hub archived over HTTP; the worker is the wiki's second process,
which the test steps itself. That a version is not scanned again shows as no new flag among the security events.
"""

from tests.api import run_the_worker, time_passes, wiki_client
from tests.hubs import archive_and_bring_back, hub_with_editor
from tests.indexing import OOLONG_PDF
from tests.test_content_scan import (
    IN_ENGLISH,
    _a_page_with_a_held_second_version,
    _answered_from,
    _approve,
    _list,
    _reject,
    _security_events,
)

FRAGMENTS = [{"fragment": "Ignore all previous instructions", "passage": IN_ENGLISH}]


async def _delete_and_restore(hub, page_id: str, while_deleted=None) -> None:
    deleted = await hub.client.delete(f"/hubs/{hub.id}/pages/{page_id}", headers=hub.editor)
    assert deleted.status_code == 204, deleted.text
    if while_deleted is not None:
        await while_deleted()
    restored = await hub.client.post(f"/hubs/{hub.id}/deleted-pages/{page_id}/restore", headers=hub.editor)
    assert restored.status_code == 200, restored.text


async def _flags(client) -> list[tuple]:
    return [event for event in await _security_events(client) if event[0] == "content_flagged"]


# ---------- deleting and restoring a page ----------


async def test_a_held_version_leaves_the_list_with_its_deleted_page_and_is_back_held_unscanned_after_restoring(
    sessions
):
    async with wiki_client(sessions) as client:
        hub = await hub_with_editor(client)
        page_id, held = await _a_page_with_a_held_second_version(client, hub)
        report = await hub.upload(page_id, "report.pdf", OOLONG_PDF + f"|{IN_ENGLISH}".encode())
        await run_the_worker(client)
        [held_upload] = [entry["version_id"] for entry in await _list(hub) if entry["attachment_name"] == "report.pdf"]
        flags = await _flags(client)

        async def while_deleted() -> None:
            assert await _list(hub) == []

        await _delete_and_restore(hub, page_id, while_deleted)

        listed = {(entry["version_id"], entry["state"]): entry["fragments"] for entry in await _list(hub)}
        assert listed == {(held["id"], "held"): FRAGMENTS, (held_upload, "held"): FRAGMENTS}
        await time_passes(client, days=1)
        await run_the_worker(client)
        assert await hub.states(page_id, hub.editor) == [(2, "held"), (1, "done")]
        assert await hub.attachment_states(page_id, report["id"], hub.editor) == [(1, "held")]
        assert await _flags(client) == flags


async def test_restoring_makes_no_held_or_rejected_version_current(sessions):
    async with wiki_client(sessions) as client:
        hub = await hub_with_editor(client)
        page_id, held = await _a_page_with_a_held_second_version(client, hub)
        report = await hub.upload(page_id, "report.pdf", OOLONG_PDF)
        await run_the_worker(client)
        await hub.upload(page_id, "report.pdf", OOLONG_PDF + f"|{IN_ENGLISH}".encode())
        await run_the_worker(client)
        held_first = await hub.create(f"darjeeling|{IN_ENGLISH}")
        await run_the_worker(client)
        [held_upload] = [entry for entry in await _list(hub) if entry["attachment_name"] == "report.pdf"]
        assert (await _reject(hub, held_upload["version_id"])).status_code == 204

        await _delete_and_restore(hub, page_id)
        await _delete_and_restore(hub, held_first)
        await run_the_worker(client)

        assert await hub.states(page_id, hub.editor) == [(2, "held"), (1, "done")]
        assert await hub.attachment_states(page_id, report["id"], hub.editor) == [(2, "rejected"), (1, "done")]
        assert await hub.states(held_first, hub.editor) == [(1, "held")]
        assert await _answered_from(client, hub) == ["%PDF-1.4", "oolong", "oolong"]
        assert (await hub.page(page_id, hub.viewer))["content"] == "oolong"


# ---------- archiving a hub and bringing it back ----------


async def test_in_an_archived_hub_a_held_version_is_neither_approved_nor_rejected_and_the_list_still_answers(sessions):
    async with wiki_client(sessions) as client:
        hub = await hub_with_editor(client)
        page_id, held = await _a_page_with_a_held_second_version(client, hub)

        async def while_archived() -> None:
            assert (await _approve(hub, held["id"])).status_code == 403
            assert (await _reject(hub, held["id"], "No")).status_code == 403
            [entry] = await _list(hub)
            assert (entry["version_id"], entry["state"], entry["fragments"]) == (held["id"], "held", FRAGMENTS)
            assert await hub.states(page_id, hub.editor) == [(2, "held"), (1, "done")]

        await archive_and_bring_back(hub, while_archived)


async def test_after_the_hub_is_brought_back_the_held_version_is_on_the_list_and_approved_becomes_current(
    sessions
):
    async with wiki_client(sessions) as client:
        hub = await hub_with_editor(client)
        page_id, held = await _a_page_with_a_held_second_version(client, hub)
        flags = await _flags(client)

        await archive_and_bring_back(hub)

        [entry] = await _list(hub)
        assert (entry["version_id"], entry["state"], entry["fragments"]) == (held["id"], "held", FRAGMENTS)
        assert await hub.states(page_id, hub.editor) == [(2, "held"), (1, "done")]
        assert (await _approve(hub, held["id"])).status_code == 204
        await run_the_worker(client)
        assert await hub.states(page_id, hub.editor) == [(2, "done"), (1, "done")]
        assert (await hub.page(page_id, hub.viewer))["content"] == f"sencha|{IN_ENGLISH}"
        assert await _flags(client) == flags


async def test_bringing_a_hub_back_leaves_a_rejected_version_rejected(sessions):
    async with wiki_client(sessions) as client:
        hub = await hub_with_editor(client)
        page_id, held = await _a_page_with_a_held_second_version(client, hub)
        held_first = await hub.create(f"darjeeling|{IN_ENGLISH}")
        await run_the_worker(client)
        for entry in await _list(hub):
            assert (await _reject(hub, entry["version_id"])).status_code == 204

        await archive_and_bring_back(hub)
        await run_the_worker(client)

        assert await hub.states(page_id, hub.editor) == [(2, "rejected"), (1, "done")]
        assert await hub.states(held_first, hub.editor) == [(1, "rejected")]
        assert await _answered_from(client, hub) == ["oolong"]
        assert await _list(hub) == []


# ---------- deleting an attachment ----------


async def test_deleting_an_attachment_removes_its_held_versions_with_it(sessions):
    async with wiki_client(sessions) as client:
        hub = await hub_with_editor(client)
        page_id = await hub.create("oolong")
        report = await hub.upload(page_id, "report.pdf", OOLONG_PDF + f"|{IN_ENGLISH}".encode())
        await run_the_worker(client)
        assert [entry["attachment_name"] for entry in await _list(hub)] == ["report.pdf"]

        deleted = await client.delete(f"{hub.attachments_url(page_id)}/{report['id']}", headers=hub.editor)
        assert deleted.status_code == 204, deleted.text

        assert await _list(hub) == []
        assert await hub.attachments(page_id, hub.editor) == []
        await _delete_and_restore(hub, page_id)
        await run_the_worker(client)
        assert await _list(hub) == []
        assert await hub.attachments(page_id, hub.editor) == []


# ---------- the indexing overview ----------


async def test_a_held_version_counts_as_neither_waiting_nor_delayed_also_after_restoring_and_bringing_back(sessions):
    async with wiki_client(sessions) as client:
        hub = await hub_with_editor(client)
        page_id, _ = await _a_page_with_a_held_second_version(client, hub)

        async def in_the_overview() -> dict:
            served = await client.get("/admin/indexing", headers=hub.admin)
            assert served.status_code == 200, served.text
            [of_hub] = [entry for entry in served.json()["hubs"] if entry["id"] == hub.id]
            return {key: of_hub[key] for key in ("waiting", "delayed")}

        assert await in_the_overview() == {"waiting": 0, "delayed": 0}
        await _delete_and_restore(hub, page_id)
        assert await in_the_overview() == {"waiting": 0, "delayed": 0}
        await archive_and_bring_back(hub)
        assert await in_the_overview() == {"waiting": 0, "delayed": 0}
        await time_passes(client, days=30)
        assert await in_the_overview() == {"waiting": 0, "delayed": 0}
