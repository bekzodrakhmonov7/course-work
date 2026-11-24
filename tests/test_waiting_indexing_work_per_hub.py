"""A hub has at most `max_waiting_indexing_jobs` versions waiting to be indexed (SR-12, spec "Limits that say why and
until when").

With that many waiting, a save of a page's text, a restore, a new page and an upload of a searchable type in the hub are
refused before anything of them is stored, with no time to try again, and each is one `limit_refused` security event.
What writes no indexing work is not refused, and once the worker has indexed some, saving works again. The limit is
set to 2 here: the hub's first page and its first save fill it.
"""

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from course_work.config import Settings, get_settings
from course_work.models import AttachmentVersion, IndexingWork, Page, PageVersion
from tests.api import WikiClient, run_the_worker, security_events, token_of, wiki_client
from tests.hubs import create_hub
from tests.test_content_scan import _a_page_with_a_held_second_version, _approve
from tests.test_held_versions_through_deleting_and_archiving import _delete_and_restore
from tests.test_index_status import _archive_and_bring_back
from tests.test_index_status import _hub as _hub_with_an_editor
from tests.test_indexing_work import _create, _hub, _save

PDF = b"%PDF-1.4\n|"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
REFUSAL = {
    "detail": "This hub has 2 versions waiting to be indexed, and may have at most 2. Try again once some have been indexed.",
    "code": "indexing_queue",
    "retry_at": None,
    "waiting": 2,
    "most": 2,
}


@pytest.fixture(autouse=True)
def _at_most_two(monkeypatch):
    monkeypatch.setattr(get_settings(), "max_waiting_indexing_jobs", 2)


async def _full_hub(client: WikiClient) -> tuple[dict, str, str]:
    """The headers of a hub administrator, a hub of theirs with 2 versions of its one page waiting, and the page."""
    headers, hub_id = await _hub(client)
    page_id = await _create(client, headers, hub_id, "oolong")
    await _save(client, headers, hub_id, page_id, "sencha")
    return headers, hub_id, page_id


async def _stored(client: WikiClient) -> tuple[int, int, int, int]:
    """How many pages, page versions, attachment versions and rows of indexing work the wiki has."""
    async with client.sessions() as db:
        return tuple(
            [await db.scalar(select(func.count()).select_from(table)) for table in (Page, PageVersion, AttachmentVersion, IndexingWork)]
        )


async def test_a_save_create_restore_and_upload_past_the_waiting_work_are_refused_storing_nothing(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id, page_id = await _full_hub(client)
        stored, paths = await _stored(client), client.storage.paths
        versions = (await client.get(f"/hubs/{hub_id}/pages/{page_id}/versions", headers=headers)).json()
        first = next(version for version in versions if version["version_number"] == 1)

        refused = [
            await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=headers, json={"content": "keemun"}),
            await client.post(f"/hubs/{hub_id}/pages", headers=headers, json={"title": "More", "content": "assam"}),
            await client.post(f"/hubs/{hub_id}/pages/{page_id}/versions/{first['id']}/restore", headers=headers),
            await client.post(
                f"/hubs/{hub_id}/pages/{page_id}/attachments", headers=headers, files={"file": ("report.pdf", PDF + b"x")}
            ),
        ]

        assert [(r.status_code, r.json()) for r in refused] == [(429, REFUSAL)] * 4
        assert all("Retry-After" not in r.headers for r in refused)
        assert await _stored(client) == stored
        assert client.storage.paths == paths
        page = (await client.get(f"/hubs/{hub_id}/pages/{page_id}", headers=headers)).json()
        assert page["content"] == "sencha"
        events = await security_events(client, type="limit_refused")
        assert [(e["outcome"], e["details"], e["hub"]["id"], e["actor"]["email"]) for e in events] == [
            ("refused", {"limit": "indexing_queue"}, hub_id, "admin@example.com")
        ] * 4


async def test_what_writes_no_indexing_work_is_not_refused_in_a_full_hub(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id, page_id = await _full_hub(client)
        pages_url = f"/hubs/{hub_id}/pages/{page_id}"

        renamed = await client.patch(pages_url, headers=headers, json={"title": "Teas"})
        unchanged = await client.patch(pages_url, headers=headers, json={"content": "sencha"})
        moved = await client.patch(pages_url, headers=headers, json={"parent_id": None})
        image = await client.post(f"{pages_url}/attachments", headers=headers, files={"file": ("leaf.png", PNG)})

        assert [r.status_code for r in (renamed, unchanged, moved, image)] == [200, 200, 200, 201]
        assert renamed.json()["title"] == "Teas"
        assert await security_events(client, type="limit_refused") == []


async def test_the_waiting_work_of_another_hub_does_not_count(sessions):
    async with wiki_client(sessions) as client:
        headers, _, _ = await _full_hub(client)
        other_id = (await create_hub(client, token_of(headers), "Coffee"))["id"]

        created = await client.post(f"/hubs/{other_id}/pages", headers=headers, json={"title": "Beans", "content": "arabica"})

        assert created.status_code == 201, created.text


async def test_once_the_worker_has_indexed_the_waiting_versions_saving_works_again(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id, page_id = await _full_hub(client)
        refused = await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=headers, json={"content": "keemun"})
        assert refused.status_code == 429, refused.text

        await run_the_worker(client)

        await _save(client, headers, hub_id, page_id, "keemun")
        await _save(client, headers, hub_id, page_id, "assam")
        uploaded = await client.post(
            f"/hubs/{hub_id}/pages/{page_id}/attachments", headers=headers, files={"file": ("report.pdf", PDF + b"x")}
        )
        assert uploaded.status_code == 429, uploaded.text
        assert uploaded.json()["waiting"] == 2


async def test_the_versions_of_attachments_count_and_a_new_version_of_a_searchable_file_is_refused(sessions):
    async with wiki_client(sessions) as client:
        hub = await _hub_with_an_editor(client)
        page_id = await hub.create("oolong")
        await hub.upload(page_id, "report.pdf", PDF + b"oolong")

        saved = await client.patch(f"/hubs/{hub.id}/pages/{page_id}", headers=hub.editor, json={"content": "sencha"})
        again = await client.post(
            hub.attachments_url(page_id), headers=hub.editor, files={"file": ("report.pdf", PDF + b"sencha")}
        )

        assert [(r.status_code, r.json().get("waiting")) for r in (saved, again)] == [(429, 2)] * 2


async def test_a_held_version_and_a_rebuild_do_not_count(sessions):
    async with wiki_client(sessions) as client:
        hub = await _hub_with_an_editor(client)
        await _a_page_with_a_held_second_version(client, hub)
        reindexed = await client.post("/admin/reindex", headers=hub.admin)
        assert reindexed.status_code == 202, reindexed.text

        # With a version held and one under rebuild, two new pages still fit, and only a third is refused.
        await hub.create("assam")
        await hub.create("keemun")
        refused = await client.post(
            f"/hubs/{hub.id}/pages", headers=hub.editor, json={"title": "More", "content": "darjeeling"}
        )

        assert (refused.status_code, refused.json().get("waiting")) == (429, 2)


async def test_approving_a_held_version_and_bringing_a_page_or_the_hub_back_are_not_refused_in_a_full_hub(sessions):
    async with wiki_client(sessions) as client:
        hub = await _hub_with_an_editor(client)
        _, held = await _a_page_with_a_held_second_version(client, hub)
        page_id = await hub.create("darjeeling")
        await run_the_worker(client)
        await hub.create("assam")
        await hub.create("keemun")
        refused = await client.patch(f"/hubs/{hub.id}/pages/{page_id}", headers=hub.editor, json={"content": "puer"})
        assert refused.status_code == 429, refused.text

        approved = await _approve(hub, held["id"])
        assert approved.status_code == 204, approved.text
        await _delete_and_restore(hub, page_id)
        await _archive_and_bring_back(hub)

        assert len(await security_events(client, type="limit_refused")) == 1


def test_a_hub_may_have_100_versions_waiting_when_the_setting_is_unset():
    assert Settings(_env_file=None).max_waiting_indexing_jobs == 100


@pytest.mark.parametrize("value", ["0", "-1", "1.5", "many", ""])
def test_the_wiki_refuses_to_start_when_the_waiting_limit_is_not_a_whole_number_above_zero(monkeypatch, value):
    monkeypatch.setenv("WIKI_MAX_WAITING_INDEXING_JOBS", value)

    with pytest.raises(ValidationError, match="max_waiting_indexing_jobs"):
        Settings(_env_file=None)
