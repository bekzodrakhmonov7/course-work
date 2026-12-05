"""Deleting cancels indexing, and restoring or bringing a hub back queues what was left (docs/adr/0013).

Pages and attachments are saved, deleted, restored and their hub archived over HTTP; the worker is the
wiki's second process, which the test steps itself (`client.worker.step()`). What a question is
answered from is what the search index finds in the hub.
"""

import asyncio

from course_work.models import WorkState
from tests.api import WikiClient, run_the_worker, wiki_client
from tests.indexing import HeldEmbedding, create_notes, empty_hub, found_passages, save_notes, worker_attempts

PDF = b"%PDF-1.4\n|"


async def _delete(client: WikiClient, headers: dict, hub_id: str, page_id: str) -> None:
    deleted = await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=headers)
    assert deleted.status_code == 204, deleted.text


async def _answered_from(client: WikiClient, hub_id: str) -> list[str]:
    """The passages of pages and attachments a question in the hub can be answered from, the PDF header left out."""
    return [text for text in await found_passages(client, hub_id) if not text.startswith("%PDF")]


async def _restore(client: WikiClient, headers: dict, hub_id: str, page_id: str) -> None:
    restored = await client.post(f"/hubs/{hub_id}/deleted-pages/{page_id}/restore", headers=headers)
    assert restored.status_code == 200, restored.text


# ---------- deleting and restoring a page ----------


async def test_a_page_deleted_while_its_newest_version_waits_has_nothing_made_current_until_it_is_restored(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id = await empty_hub(client)
        page_id = await create_notes(client, headers, hub_id, "oolong")
        await run_the_worker(client)
        await save_notes(client, headers, hub_id, page_id, "sencha")

        await _delete(client, headers, hub_id, page_id)

        assert await worker_attempts(client) == []
        await _restore(client, headers, hub_id, page_id)
        # The current version answers at once; the unfinished newest one is not current yet.
        assert await found_passages(client, hub_id) == ["oolong"]
        assert await worker_attempts(client) == [WorkState.done]
        assert await found_passages(client, hub_id) == ["sencha"]


async def test_a_page_deleted_while_the_worker_embeds_its_newest_version_has_nothing_made_current(sessions):
    embedding = HeldEmbedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        headers, hub_id = await empty_hub(client)
        page_id = await create_notes(client, headers, hub_id, "oolong")
        await run_the_worker(client)
        await save_notes(client, headers, hub_id, page_id, "sencha")
        embedding.hold()
        embedding_it = asyncio.create_task(client.worker.step())
        await embedding.asked.wait()

        await _delete(client, headers, hub_id, page_id)
        embedding.answer.set()

        assert (await embedding_it).state == WorkState.cancelled
        assert await worker_attempts(client) == []
        await _restore(client, headers, hub_id, page_id)
        assert await found_passages(client, hub_id) == ["oolong"]
        assert await worker_attempts(client) == [WorkState.done]
        assert await found_passages(client, hub_id) == ["sencha"]


async def test_restoring_a_page_whose_newest_version_was_current_writes_no_work_and_it_answers_at_once(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id = await empty_hub(client)
        page_id = await create_notes(client, headers, hub_id, "oolong")
        await run_the_worker(client)
        await _delete(client, headers, hub_id, page_id)
        assert await found_passages(client, hub_id) == []

        await _restore(client, headers, hub_id, page_id)

        assert await found_passages(client, hub_id) == ["oolong"]
        assert await client.worker.step() is None


async def test_restoring_a_page_queues_the_unfinished_newest_versions_of_the_pages_and_attachments_back_with_it(
    sessions,
):
    async with wiki_client(sessions) as client:
        headers, hub_id = await empty_hub(client)
        handbook_id = await create_notes(client, headers, hub_id, "")
        chapter = await client.post(
            f"/hubs/{hub_id}/pages", headers=headers, json={"title": "Chapter", "content": "oolong", "parent_id": handbook_id}
        )
        assert chapter.status_code == 201, chapter.text
        chapter_id = chapter.json()["id"]
        attachments_url = f"/hubs/{hub_id}/pages/{chapter_id}/attachments"
        for data in (PDF + b"assam", PDF + b"darjeeling"):
            uploaded = await client.post(attachments_url, headers=headers, files={"file": ("report.pdf", data)})
            assert uploaded.status_code == 201, uploaded.text
            await run_the_worker(client)
        await save_notes(client, headers, hub_id, chapter_id, "sencha")
        uploaded = await client.post(attachments_url, headers=headers, files={"file": ("report.pdf", PDF + b"keemun")})
        assert uploaded.status_code == 201, uploaded.text

        await _delete(client, headers, hub_id, handbook_id)
        assert await worker_attempts(client) == []
        await _restore(client, headers, hub_id, handbook_id)

        assert await _answered_from(client, hub_id) == ["darjeeling", "oolong"]
        assert await worker_attempts(client) == [WorkState.done] * 2
        assert await _answered_from(client, hub_id) == ["keemun", "sencha"]


# ---------- deleting an attachment ----------


async def test_deleting_an_attachment_cancels_its_work_waiting_or_in_the_workers_hands(sessions):
    embedding = HeldEmbedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        headers, hub_id = await empty_hub(client)
        page_id = await create_notes(client, headers, hub_id, "")
        await run_the_worker(client)
        attachments_url = f"/hubs/{hub_id}/pages/{page_id}/attachments"

        async def upload(name: str) -> str:
            uploaded = await client.post(attachments_url, headers=headers, files={"file": (name, PDF + b"oolong")})
            assert uploaded.status_code == 201, uploaded.text
            return uploaded.json()["id"]

        async def delete(attachment_id: str) -> None:
            deleted = await client.delete(f"{attachments_url}/{attachment_id}", headers=headers)
            assert deleted.status_code == 204, deleted.text

        await delete(await upload("waiting.pdf"))
        assert await worker_attempts(client) == []

        in_hand = await upload("in-hand.pdf")
        embedding.hold()
        embedding_it = asyncio.create_task(client.worker.step())
        await embedding.asked.wait()
        await delete(in_hand)
        embedding.answer.set()

        assert (await embedding_it).state == WorkState.cancelled
        assert await worker_attempts(client) == []
        assert await found_passages(client, hub_id) == []


# ---------- archiving a hub and bringing it back ----------


async def test_work_waiting_when_the_hub_is_archived_is_cancelled_and_runs_after_the_hub_is_brought_back(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id = await empty_hub(client)
        page_id = await create_notes(client, headers, hub_id, "oolong")
        await run_the_worker(client)
        await save_notes(client, headers, hub_id, page_id, "sencha")

        assert (await client.post(f"/admin/hubs/{hub_id}/archive", headers=headers)).status_code == 200
        refused = await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=headers, json={"content": "keemun"})
        assert refused.status_code == 403, refused.text

        assert await worker_attempts(client) == []
        # An archived hub answers nothing (FR-10).
        assert await found_passages(client, hub_id) == []
        assert (await client.post(f"/admin/hubs/{hub_id}/bring-back", headers=headers)).status_code == 200
        assert await worker_attempts(client) == [WorkState.done]
        assert await found_passages(client, hub_id) == ["sencha"]


async def test_bringing_a_hub_back_writes_no_work_for_current_versions_nor_for_deleted_pages(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id = await empty_hub(client)
        page_id = await create_notes(client, headers, hub_id, "oolong")
        uploaded = await client.post(
            f"/hubs/{hub_id}/pages/{page_id}/attachments", headers=headers, files={"file": ("report.pdf", PDF + b"assam")}
        )
        assert uploaded.status_code == 201, uploaded.text
        deleted_id = await create_notes(client, headers, hub_id, "sencha")
        await run_the_worker(client)
        await save_notes(client, headers, hub_id, deleted_id, "keemun")
        await _delete(client, headers, hub_id, deleted_id)

        assert (await client.post(f"/admin/hubs/{hub_id}/archive", headers=headers)).status_code == 200
        assert (await client.post(f"/admin/hubs/{hub_id}/bring-back", headers=headers)).status_code == 200

        assert await client.worker.step() is None
        assert await _answered_from(client, hub_id) == ["assam", "oolong"]
        # Nothing runs for the deleted page until it is restored.
        await _restore(client, headers, hub_id, deleted_id)
        assert await worker_attempts(client) == [WorkState.done]
        assert await _answered_from(client, hub_id) == ["assam", "keemun", "oolong"]
