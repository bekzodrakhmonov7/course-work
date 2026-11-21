"""A rebuild makes the passages of a current version again, and the version stays current throughout.

A system administrator asks for it over HTTP (`/admin/reindex`); the worker is
the wiki's second process, which the test steps itself (`client.worker.step()`).
The test renames the installation's default embedding model, and the model the hubs name with it
(`_rename_the_default_embedding_model`), so that the passages a rebuild makes are told from those it replaces
by the model that made them.
"""

import asyncio
import uuid

from sqlalchemy import select, update

from course_work.models import Hub as HubRow, PageChunk, WorkState
from course_work.services.indexing import IndexingWorker
from tests.api import WikiClient, auth_header, run_the_worker, wiki_client
from tests.fakes import fake_embedding, make_search_index
from tests.hubs import create_hub
from tests.test_auth_hubs_pages import _setup_hub_with_members

PDF = b"%PDF-1.4\n|darjeeling"


async def _rename_the_default_embedding_model(client: WikiClient, name: str) -> None:
    """The installation's default embedding model renamed `name`, and every hub indexed by it naming it so."""
    client.providers.rename_default_embedding_model(name)
    async with client.sessions() as session:
        await session.execute(update(HubRow).where(HubRow.embedding_provider == "local").values(embedding_model=name))
        await session.commit()


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


class Embedding:
    """The fake embedding model.

    After `hold(text)`, a request to embed passages among which is `text` waits until the test sets `answer`.
    """

    def __init__(self):
        self._inner = fake_embedding()
        self._held: str | None = None
        self.asked = asyncio.Event()
        self.answer = asyncio.Event()

    def hold(self, text: str) -> None:
        self._held = text

    async def aembed_documents(self, texts):
        if self._held in texts:
            self.asked.set()
            await self.answer.wait()
        return await self._inner.aembed_documents(texts)

    async def aembed_query(self, query):
        return await self._inner.aembed_query(query)


class Hub:
    """A hub with an editor and a viewer, created by the first system administrator."""

    def __init__(self, client: WikiClient, ctx: dict):
        self.client, self.id, self.admin_token = client, ctx["hub_id"], ctx["admin_token"]
        self.admin = auth_header(ctx["admin_token"])
        self.editor = auth_header(ctx["editor_token"])
        self.viewer = auth_header(ctx["viewer_token"])

    async def create(self, content: str) -> str:
        created = await self.client.post(
            f"/hubs/{self.id}/pages", headers=self.editor, json={"title": "Notes", "content": content}
        )
        assert created.status_code == 201, created.text
        return created.json()["id"]

    async def save(self, page_id: str, content: str) -> None:
        saved = await self.client.patch(
            f"/hubs/{self.id}/pages/{page_id}", headers=self.editor, json={"content": content}
        )
        assert saved.status_code == 200, saved.text

    async def read(self, page_id: str, headers: dict) -> dict:
        read = await self.client.get(f"/hubs/{self.id}/pages/{page_id}", headers=headers)
        assert read.status_code == 200, read.text
        return read.json()

    async def upload(self, page_id: str, name: str, data: bytes) -> dict:
        uploaded = await self.client.post(
            f"/hubs/{self.id}/pages/{page_id}/attachments", headers=self.editor, files={"file": (name, data)}
        )
        assert uploaded.status_code == 201, uploaded.text
        return uploaded.json()

    async def answered_from(self, *, ids: bool = False):
        """The passages a question in the hub can be answered from: their texts, or the set of their ids."""
        found = await self.client.search_index.search("anything", [uuid.UUID(self.id)], limit=50)
        return {p.id for p in found} if ids else sorted(p.text for p in found)

    async def reindex(self):
        return await self.client.post("/admin/reindex", headers=self.admin)


async def _hub(client: WikiClient) -> Hub:
    hub = Hub(client, await _setup_hub_with_members(client))
    await run_the_worker(client)
    return hub


async def _passages(client: WikiClient, hub_id: str | None = None) -> list[tuple[str, str | None]]:
    """The text of every passage of the hub, or of the wiki, current or not, with the model that made it."""
    query = select(PageChunk.content, PageChunk.embedding_model)
    if hub_id is not None:
        query = query.where(PageChunk.hub_id == uuid.UUID(hub_id))
    async with client.sessions() as session:
        return sorted(tuple(row) for row in await session.execute(query))


async def _attempts(client: WikiClient) -> list[WorkState]:
    """Run the worker until nothing is due; what came of each piece of work it took."""
    attempts = []
    while (attempt := await client.worker.step()) is not None:
        attempts.append(attempt.state)
    return attempts


# ---------- the model that made a passage ----------


async def test_a_passage_names_the_model_that_made_it(client):
    hub = await _hub(client)
    page_id = await hub.create("oolong|assam")
    await hub.upload(page_id, "notes.pdf", PDF)

    await run_the_worker(client)

    assert await _passages(client, hub.id) == [
        ("%PDF-1.4", "fake-embedding"),
        ("assam", "fake-embedding"),
        ("darjeeling", "fake-embedding"),
        ("oolong", "fake-embedding"),
    ]


# ---------- a rebuild ----------


async def test_during_a_rebuild_the_version_stays_current_and_answers_come_from_its_old_passages(sessions):
    embedding = Embedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("oolong|assam")
        await run_the_worker(client)
        # The rebuild is by the same model, whose passages a question is compared with; they are told by their ids.
        old = await hub.answered_from(ids=True)

        assert (await hub.reindex()).status_code == 202
        embedding.hold("oolong")
        rebuilding = asyncio.create_task(_attempts(client))
        await asyncio.wait_for(embedding.asked.wait(), 10)

        # The rebuild has read and embedded the text, and written nothing yet.
        assert (await hub.read(page_id, hub.viewer))["content"] == "oolong|assam"
        assert await hub.answered_from() == ["assam", "oolong"]
        assert await hub.answered_from(ids=True) == old
        embedding.answer.set()
        assert set(await rebuilding) == {WorkState.done}

        # One set of passages, the new one, of the same version, which stayed current.
        assert await _passages(client, hub.id) == [("assam", "fake-embedding"), ("oolong", "fake-embedding")]
        assert await hub.answered_from() == ["assam", "oolong"]
        assert not (await hub.answered_from(ids=True)) & old
        read = await hub.read(page_id, hub.editor)
        assert (read["latest_version_number"], read["current_version_number"]) == (1, 1)


async def test_a_save_during_a_rebuild_becomes_current_and_the_rebuild_of_the_overtaken_version_writes_nothing(
    sessions,
):
    embedding = Embedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("oolong")
        await run_the_worker(client)
        await _rename_the_default_embedding_model(client, "new-model")
        await hub.reindex()
        embedding.hold("oolong")
        rebuilding = asyncio.create_task(_attempts(client))
        await asyncio.wait_for(embedding.asked.wait(), 10)

        # The save is indexed by a second worker while the rebuild is in the first one's hands.
        await hub.save(page_id, "sencha")
        other = IndexingWorker(
            session_factory=client.sessions,
            search_index=make_search_index(client.sessions, providers=client.providers),
            now=client.clock,
        )
        while await other.step() is not None:
            pass
        embedding.answer.set()

        assert WorkState.skipped in await rebuilding
        assert await _passages(client, hub.id) == [("sencha", "new-model")]
        assert await hub.answered_from() == ["sencha"]
        assert (await hub.read(page_id, hub.viewer))["content"] == "sencha"


async def test_a_newer_version_waiting_does_not_stop_the_rebuild_of_the_current_one(sessions):
    embedding = Embedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("oolong")
        await run_the_worker(client)
        await _rename_the_default_embedding_model(client, "new-model")
        rebuilds = (await hub.reindex()).json()["versions"]
        client.clock.pass_(minutes=1)
        await hub.save(page_id, "sencha")

        # The rebuilds have waited longest: the current version gets its new passages, the save still waits.
        assert [(await client.worker.step()).state for _ in range(rebuilds)] == [WorkState.done] * rebuilds
        assert await _passages(client, hub.id) == [("oolong", "new-model")]
        assert await _attempts(client) == [WorkState.done]
        assert await _passages(client, hub.id) == [("sencha", "new-model")]


async def test_the_reindex_endpoint_answers_before_any_work_is_done_and_every_current_version_is_rebuilt(sessions):
    embedding = Embedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("oolong")
        await hub.upload(page_id, "notes.pdf", PDF)
        await hub.upload(page_id, "chart.png", PNG)
        deleted_id = await hub.create("assam")
        archived = (await create_hub(client, hub.admin_token, "Archive"))["id"]
        created = await client.post(
            f"/hubs/{archived}/pages", headers=hub.admin, json={"title": "Old", "content": "pu-erh"}
        )
        assert created.status_code == 201, created.text
        await run_the_worker(client)
        deleting = await client.delete(f"/hubs/{hub.id}/pages/{deleted_id}", headers=hub.admin)
        assert deleting.status_code in (200, 204), deleting.text
        archiving = await client.post(f"/admin/hubs/{archived}/archive", headers=hub.admin)
        assert archiving.status_code == 200, archiving.text
        before = await _passages(client)
        await _rename_the_default_embedding_model(client, "new-model")

        for someone in (hub.editor, hub.viewer):
            assert (await client.post("/admin/reindex", headers=someone)).status_code == 403
        reindexed = await hub.reindex()

        assert reindexed.status_code == 202, reindexed.text
        # The starter page, the page, its PDF, the deleted page and the archived hub's page; not the image.
        assert reindexed.json() == {"versions": 5}
        assert await _passages(client) == before
        assert set(await _attempts(client)) == {WorkState.done}
        after = await _passages(client)
        assert {model for _, model in after} == {"new-model"}
        assert [text for text, _ in after] == [text for text, _ in before]


# ---------- with deleting, restoring, archiving and bringing back ----------


async def test_a_rebuild_waiting_when_its_page_is_deleted_or_its_hub_archived_is_done_and_new_versions_stay_cancelled(
    sessions,
):
    embedding = Embedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        deleted_id = await hub.create("oolong")
        await hub.upload(deleted_id, "notes.pdf", PDF)
        kept_id = await hub.create("assam")
        await run_the_worker(client)
        before = await _passages(client, hub.id)
        await _rename_the_default_embedding_model(client, "new-model")
        rebuilds = (await hub.reindex()).json()["versions"]
        await hub.save(deleted_id, "sencha")
        await hub.save(kept_id, "pu-erh")

        deleted = await client.delete(f"/hubs/{hub.id}/pages/{deleted_id}", headers=hub.editor)
        assert deleted.status_code == 204, deleted.text
        archived = await client.post(f"/admin/hubs/{hub.id}/archive", headers=hub.admin)
        assert archived.status_code == 200, archived.text

        # Every rebuild is done, of the deleted page and its file in the archived hub too; the new versions are not.
        assert await _attempts(client) == [WorkState.done] * rebuilds
        assert await _passages(client, hub.id) == [(text, "new-model") for text, _ in before]

        # What was left is queued by bringing the hub back and restoring the page, as without a rebuild.
        brought_back = await client.post(f"/admin/hubs/{hub.id}/bring-back", headers=hub.admin)
        assert brought_back.status_code == 200, brought_back.text
        assert await _attempts(client) == [WorkState.done]
        restored = await client.post(f"/hubs/{hub.id}/deleted-pages/{deleted_id}/restore", headers=hub.editor)
        assert restored.status_code == 200, restored.text
        assert await _attempts(client) == [WorkState.done]
        assert {"sencha", "pu-erh"} <= set(await hub.answered_from())


async def test_a_rebuild_in_a_workers_hands_when_its_page_is_deleted_and_its_hub_archived_is_done(sessions):
    embedding = Embedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("oolong")
        await run_the_worker(client)
        await _rename_the_default_embedding_model(client, "new-model")
        await hub.reindex()
        embedding.hold("oolong")
        rebuilding = asyncio.create_task(_attempts(client))
        await asyncio.wait_for(embedding.asked.wait(), 10)

        deleted = await client.delete(f"/hubs/{hub.id}/pages/{page_id}", headers=hub.editor)
        assert deleted.status_code == 204, deleted.text
        archived = await client.post(f"/admin/hubs/{hub.id}/archive", headers=hub.admin)
        assert archived.status_code == 200, archived.text
        embedding.answer.set()

        assert set(await rebuilding) == {WorkState.done}
        assert ("oolong", "new-model") in await _passages(client, hub.id)
