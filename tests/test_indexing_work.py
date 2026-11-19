"""A saved page is indexed by the worker, and a restart loses nothing (docs/adr/0013).

Pages are saved over HTTP; the worker is a separate process, which the test
steps itself (`client.worker.step()`), over the same database and with the
same clock. The extractor and the embedding model are fakes the test makes fail.
"""

import asyncio
import uuid
from datetime import timedelta

from course_work.models import IndexingState
from course_work.services.indexing import IndexingWorker
from course_work.services.search_index import UNREADABLE_PAGE
from tests.api import WikiClient, add_first_system_administrator, auth_header, login, run_the_worker, wiki_client
from tests.fakes import FakeExtractor, UnreliableEmbedding, fake_embedding
from tests.hubs import create_hub


async def _hub(client: WikiClient) -> tuple[dict, str]:
    """The headers of a hub administrator and a hub of theirs, with nothing waiting to be indexed."""
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    return auth_header(token), (await create_hub(client, token, "Tea"))["id"]


async def _create(client: WikiClient, headers: dict, hub_id: str, content: str) -> str:
    created = await client.post(f"/hubs/{hub_id}/pages", headers=headers, json={"title": "Notes", "content": content})
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def _save(client: WikiClient, headers: dict, hub_id: str, page_id: str, content: str) -> None:
    saved = await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=headers, json={"content": content})
    assert saved.status_code == 200, saved.text


async def _restore_first_version(client: WikiClient, headers: dict, hub_id: str, page_id: str) -> None:
    versions = (await client.get(f"/hubs/{hub_id}/pages/{page_id}/versions", headers=headers)).json()
    first = next(version for version in versions if version["version_number"] == 1)
    restored = await client.post(f"/hubs/{hub_id}/pages/{page_id}/versions/{first['id']}/restore", headers=headers)
    assert restored.status_code == 200, restored.text


async def _attempts(client: WikiClient) -> list[IndexingState]:
    """Run the worker until nothing is due; what came of each piece of work it took."""
    attempts = []
    while (attempt := await client.worker.step()) is not None:
        attempts.append(attempt.state)
    return attempts


async def _found(client: WikiClient, hub_id: str) -> list[str]:
    """Every passage a question in the hub can be answered from."""
    return sorted(p.text for p in await client.search_index.search("anything", [uuid.UUID(hub_id)], limit=50))


class HeldEmbedding:
    """The fake embedding model, holding requests to embed passages once `hold` is called, until the test lets them go."""

    def __init__(self):
        self._inner = fake_embedding()
        self.embedded = 0
        self.asked = asyncio.Event()
        self.answer = asyncio.Event()
        self.answer.set()

    def hold(self) -> None:
        self.asked.clear()
        self.answer.clear()

    async def aembed_documents(self, texts):
        self.embedded += 1
        self.asked.set()
        await self.answer.wait()
        return await self._inner.aembed_documents(texts)

    async def aembed_query(self, query):
        return await self._inner.aembed_query(query)


# ---------- a save and its work ----------


async def test_every_version_is_committed_with_its_indexing_work_and_nothing_else_writes_any(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id = await _hub(client)
        page_id = await _create(client, headers, hub_id, "oolong")
        await _save(client, headers, hub_id, page_id, "sencha")
        await _save(client, headers, hub_id, page_id, "sencha")
        await _restore_first_version(client, headers, hub_id, page_id)
        shelf_id = await _create(client, headers, hub_id, "")
        moved = await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=headers, json={"parent_id": shelf_id})
        assert moved.status_code == 200, moved.text
        refused = await client.post(
            f"/hubs/{hub_id}/pages", headers=headers, json={"title": "Orphan", "parent_id": str(uuid.uuid4())}
        )
        assert refused.status_code == 404, refused.text

        versions = (await client.get(f"/hubs/{hub_id}/pages/{page_id}/versions", headers=headers)).json()
        # Three versions of the page and one of the shelf: four pieces of work, each taken once.
        # The first two versions were overtaken before the worker ran.
        assert len(versions) == 3
        assert sorted(await _attempts(client)) == [IndexingState.done] * 2 + [IndexingState.skipped] * 2
        assert await _found(client, hub_id) == ["oolong"]


async def test_the_waiting_work_of_an_erased_page_goes_with_its_versions(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id = await _hub(client)
        page_id = await _create(client, headers, hub_id, "oolong")
        deleted = await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=headers)
        assert deleted.status_code == 204, deleted.text

        # Past its period of restoring, the page is erased when the deleted pages are next listed.
        client.clock.pass_(days=31)
        listed = await client.get(f"/hubs/{hub_id}/deleted-pages", headers=headers)
        assert listed.status_code == 200, listed.text

        assert await _attempts(client) == []


async def test_a_save_committed_while_no_worker_runs_is_indexed_when_a_worker_starts(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id = await _hub(client)
        await _create(client, headers, hub_id, "oolong|sencha")
        assert await _found(client, hub_id) == []

    # The wiki is started again: a new process over the same database.
    async with wiki_client(sessions) as restarted:
        await run_the_worker(restarted)

        assert await _found(restarted, hub_id) == ["oolong", "sencha"]


async def test_work_that_comes_to_run_in_an_archived_hub_writes_nothing_and_bringing_the_hub_back_catches_up(sessions):
    async with wiki_client(sessions) as client:
        headers, hub_id = await _hub(client)
        page_id = await _create(client, headers, hub_id, "oolong")
        await run_the_worker(client)
        await _save(client, headers, hub_id, page_id, "sencha")
        assert (await client.post(f"/admin/hubs/{hub_id}/archive", headers=headers)).status_code == 200

        await run_the_worker(client)
        assert await _found(client, hub_id) == ["oolong"]

        assert (await client.post(f"/admin/hubs/{hub_id}/bring-back", headers=headers)).status_code == 200
        await run_the_worker(client)
        assert await _found(client, hub_id) == ["sencha"]


async def test_a_save_is_accepted_while_the_model_runtime_is_unavailable(sessions):
    embedding = UnreliableEmbedding(size=16)
    async with wiki_client(sessions, embedding=embedding) as client:
        headers, hub_id = await _hub(client)
        embedding.fail = True

        page_id = await _create(client, headers, hub_id, "oolong")
        await _save(client, headers, hub_id, page_id, "sencha")
        await _restore_first_version(client, headers, hub_id, page_id)

        # The newest version waits for the model; the two it overtook are skipped.
        assert sorted(await _attempts(client)) == [IndexingState.queued] + [IndexingState.skipped] * 2


async def test_the_api_process_neither_extracts_nor_embeds_for_a_page_save(sessions):
    extractor, embedding = FakeExtractor(), UnreliableEmbedding(size=16)
    async with wiki_client(sessions, extractor=extractor, embedding=embedding) as client:
        headers, hub_id = await _hub(client)
        read_before, embedded_before = extractor.pages_read, embedding.embedded

        page_id = await _create(client, headers, hub_id, "oolong")
        await _save(client, headers, hub_id, page_id, "sencha")
        await _restore_first_version(client, headers, hub_id, page_id)

        assert (extractor.pages_read, embedding.embedded) == (read_before, embedded_before)
        # The worker does it, for the newest version: the two it overtook are skipped.
        await run_the_worker(client)
        assert (extractor.pages_read, embedding.embedded) == (read_before + 1, embedded_before + 1)


# ---------- workers ----------


async def test_work_taken_by_a_worker_that_then_stops_is_taken_again_and_finished(sessions):
    embedding = HeldEmbedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        headers, hub_id = await _hub(client)
        await _create(client, headers, hub_id, "oolong")
        embedding.hold()

        stopping = asyncio.create_task(client.worker.step())
        await embedding.asked.wait()
        stopping.cancel()
        embedding.answer.set()

        another = IndexingWorker(session_factory=sessions, search_index=client.search_index, now=client.clock)
        # The work stays the stopped worker's for a while.
        assert await another.step() is None
        client.clock.pass_(minutes=10)
        assert (await another.step()).state == IndexingState.done
        assert await _found(client, hub_id) == ["oolong"]


async def test_two_workers_stepped_at_once_index_a_version_once(sessions):
    embedding = UnreliableEmbedding(size=16)
    async with wiki_client(sessions, embedding=embedding) as client:
        headers, hub_id = await _hub(client)
        workers = [
            IndexingWorker(session_factory=sessions, search_index=client.search_index, now=client.clock)
            for _ in range(2)
        ]

        # Several rounds, so that a race lost by chance once cannot hide one won by chance.
        for round_ in range(10):
            await _create(client, headers, hub_id, f"oolong {round_}")
            embedded_before = embedding.embedded

            attempts = await asyncio.gather(*(worker.step() for worker in workers))

            assert sorted(attempt is not None for attempt in attempts) == [False, True]
            assert embedding.embedded - embedded_before == 1
        assert await _attempts(client) == []


# ---------- failures ----------


async def test_while_the_embedding_model_fails_the_work_is_tried_again_ever_later_and_never_ends_as_failed(sessions):
    embedding = UnreliableEmbedding(size=16)
    async with wiki_client(sessions, embedding=embedding) as client:
        headers, hub_id = await _hub(client)
        embedding.fail = True
        embedded_before = embedding.embedded
        await _create(client, headers, hub_id, "oolong")

        attempted_at = []
        for _ in range(12):
            attempt = await client.worker.step()
            assert attempt.state == IndexingState.queued, attempt
            assert attempt.failure == "embedding provider failed (ConnectionError)"
            attempted_at.append(client.clock())
            # Nothing is tried before its time.
            client.clock.now = attempt.next_attempt_at - timedelta(seconds=1)
            assert await client.worker.step() is None
            client.clock.pass_(seconds=1)

        pauses = [later - earlier for earlier, later in zip(attempted_at, attempted_at[1:])]
        assert pauses[0] == timedelta(minutes=1)
        assert pauses == sorted(pauses)
        assert max(pauses) == pauses[-1] == timedelta(hours=1)
        assert embedding.embedded - embedded_before == 12

        # The model works again, and nobody does anything but wait.
        embedding.fail = False
        assert (await client.worker.step()).state == IndexingState.done
        assert await _found(client, hub_id) == ["oolong"]


async def test_text_that_cannot_be_extracted_fails_after_one_attempt_and_the_earlier_passages_still_answer(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        headers, hub_id = await _hub(client)
        page_id = await _create(client, headers, hub_id, "oolong")
        await run_the_worker(client)
        extractor.fail = True
        await _save(client, headers, hub_id, page_id, "sencha")

        attempt = await client.worker.step()

        assert (attempt.state, attempt.failure) == (IndexingState.failed, UNREADABLE_PAGE)
        client.clock.pass_(days=1)
        assert await _attempts(client) == []
        assert await _found(client, hub_id) == ["oolong"]
