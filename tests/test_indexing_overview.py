"""System administrators have an indexing overview of the whole wiki, and hurry delayed work (FR-08).

The overview is read over HTTP (`/admin/indexing`); the worker is the wiki's second
process, which the test steps itself (`client.worker.step()`). The embedding model
is a fake the test makes fail, and the clock is the one the test moves.
"""

from datetime import datetime, timedelta

from tests.api import (
    WikiClient,
    add_first_system_administrator,
    add_system_administrator,
    add_user,
    auth_header,
    login,
    run_the_worker,
    signed_in,
    time_passes,
    wiki_client,
)
from tests.fakes import FakeExtractor, UnreliableEmbedding
from tests.hubs import STARTER_HUB, add_member, create_hub
from tests.wiki_wide_settings import setting_set

MODEL_DOWN = "embedding provider failed (ConnectionError)"
NOTHING = {
    "waiting": 0,
    "delayed": 0,
    "delay_reasons": [],
    "oldest_delayed_saved_at": None,
    "rebuild": None,
    "without_embedding_model": False,
}


class Wiki:
    """The first system administrator, signed in, with hubs they create and an editor in each."""

    def __init__(self, client: WikiClient, token: str, editor: dict, editor_header: dict[str, str]):
        self.client, self.token = client, token
        self.admin = auth_header(token)
        self.editor_id, self.editor = editor["id"], editor_header

    async def hub(self, name: str) -> str:
        hub_id = (await create_hub(self.client, self.token, name))["id"]
        await add_member(self.client, self.token, hub_id, self.editor_id, "editor")
        return hub_id

    async def create(self, hub_id: str, content: str, title: str = "Notes") -> dict:
        created = await self.client.post(
            f"/hubs/{hub_id}/pages", headers=self.editor, json={"title": title, "content": content}
        )
        assert created.status_code == 201, created.text
        return created.json()

    async def index_state(self, hub_id: str, page_id: str) -> tuple[str, bool]:
        """The index status of the page's newest version, as its editor is served it: its state and delayed mark."""
        read = await self.client.get(f"/hubs/{hub_id}/pages/{page_id}", headers=self.editor)
        assert read.status_code == 200, read.text
        return read.json()["index_status"]["state"], read.json()["index_status"]["delayed"]

    async def overview(self, headers: dict | None = None) -> dict:
        served = await self.client.get("/admin/indexing", headers=headers or self.admin)
        assert served.status_code == 200, served.text
        return served.json()

    async def of_hubs(self, headers: dict | None = None) -> dict[str, dict]:
        """The overview's entry of each hub, by name, without its id and name."""
        return {
            hub["name"]: {key: value for key, value in hub.items() if key not in ("id", "name")}
            for hub in (await self.overview(headers))["hubs"]
        }

    async def delayed_too_long(self) -> bool:
        return (await self.overview())["delayed_too_long"]


async def _wiki(client: WikiClient) -> Wiki:
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    editor = await add_user(client, "editor@example.com")
    return Wiki(client, token, editor, await signed_in(client, editor))


async def test_with_the_embedding_model_failing_the_overview_counts_the_delayed_versions_of_each_hub_and_names_the_cause(
    sessions,
):
    embedding = UnreliableEmbedding(size=16)
    async with wiki_client(sessions, embedding=embedding) as client:
        wiki = await _wiki(client)
        tea, coffee = await wiki.hub("Tea"), await wiki.hub("Coffee")
        first = await wiki.create(tea, "oolong")
        client.clock.pass_(minutes=1)
        await wiki.create(tea, "sencha")
        await wiki.create(coffee, "arabica")

        # Saved, and not tried yet: waiting, none delayed.
        hubs = await wiki.of_hubs()
        assert hubs["Tea"] == {**NOTHING, "waiting": 2}
        assert hubs["Coffee"] == {**NOTHING, "waiting": 1}
        assert hubs[STARTER_HUB] == NOTHING

        embedding.fail = True
        await run_the_worker(client)

        hubs = await wiki.of_hubs()
        [saved] = (await client.get(f"/hubs/{tea}/pages/{first['id']}/versions", headers=wiki.editor)).json()
        assert hubs["Tea"] == {
            **NOTHING,
            "waiting": 2,
            "delayed": 2,
            "delay_reasons": [{"reason": MODEL_DOWN, "versions": 2}],
            "oldest_delayed_saved_at": saved["created_at"],
        }
        assert (hubs["Coffee"]["waiting"], hubs["Coffee"]["delayed"]) == (1, 1)
        assert hubs["Coffee"]["delay_reasons"] == [{"reason": MODEL_DOWN, "versions": 1}]
        assert hubs[STARTER_HUB] == NOTHING
        # Hubs are named and ordered as in the hub directory.
        directory = (await client.get("/admin/hubs", headers=wiki.admin)).json()
        assert [(h["id"], h["name"]) for h in (await wiki.overview())["hubs"]] == [
            (h["id"], h["name"]) for h in directory
        ]


async def test_the_overview_carries_no_title_attachment_name_or_text_of_the_hubs_it_counts(sessions):
    embedding = UnreliableEmbedding(size=16)
    async with wiki_client(sessions, embedding=embedding) as client:
        wiki = await _wiki(client)
        tea = await wiki.hub("Tea")
        page = await wiki.create(tea, "classified darjeeling", title="Secret plans")
        uploaded = await client.post(
            f"/hubs/{tea}/pages/{page['id']}/attachments",
            headers=wiki.editor,
            files={"file": ("confidential-report.pdf", b"%PDF-1.4\n|smuggled assam")},
        )
        assert uploaded.status_code == 201, uploaded.text
        embedding.fail = True
        await run_the_worker(client)

        served = await client.get("/admin/indexing", headers=wiki.admin)

        assert served.json()["hubs"][1]["name"] == "Tea"
        assert served.json()["hubs"][1]["delayed"] == 2
        for planted in ("Secret plans", "classified", "darjeeling", "confidential-report", "smuggled", "assam"):
            assert planted not in served.text


async def test_a_system_administrator_who_is_a_member_of_no_hub_is_served_the_overview(sessions):
    embedding = UnreliableEmbedding(size=16)
    async with wiki_client(sessions, embedding=embedding) as client:
        wiki = await _wiki(client)
        tea = await wiki.hub("Tea")
        await wiki.create(tea, "oolong")
        embedding.fail = True
        await run_the_worker(client)
        second = await signed_in(client, await add_system_administrator(client, "second@example.com"))

        hubs = await wiki.of_hubs(second)

        assert (hubs["Tea"]["waiting"], hubs["Tea"]["delayed"]) == (1, 1)
        assert set(hubs) == {STARTER_HUB, "Tea"}
        hurried = await client.post("/admin/indexing/hurry", headers=second)
        assert (hurried.status_code, hurried.json()) == (200, {"hurried": 1})


async def test_everyone_but_system_administrators_is_refused_hub_administrators_included(sessions):
    async with wiki_client(sessions) as client:
        wiki = await _wiki(client)
        hub_administrator = await add_user(client, "hub-admin@example.com")
        tea = (await create_hub(client, wiki.token, "Tea", hub_administrator_id=hub_administrator["id"]))["id"]
        hub_administrator_token = await login(client, "hub-admin@example.com")
        await add_member(client, hub_administrator_token, tea, wiki.editor_id, "editor")
        viewer = await add_user(client, "viewer@example.com")
        await add_member(client, hub_administrator_token, tea, viewer["id"], "viewer")

        for headers, refused in (
            (await signed_in(client, hub_administrator), 403),
            (wiki.editor, 403),
            (await signed_in(client, viewer), 403),
            ({}, 401),
        ):
            assert (await client.get("/admin/indexing", headers=headers)).status_code == refused
            assert (await client.post("/admin/indexing/hurry", headers=headers)).status_code == refused


async def test_the_notice_is_due_once_a_delay_is_older_than_the_threshold_and_goes_when_nothing_is_delayed(
    sessions,
):
    embedding = UnreliableEmbedding(size=16)
    async with wiki_client(sessions, embedding=embedding) as client:
        wiki = await _wiki(client)
        tea = await wiki.hub("Tea")
        page = await wiki.create(tea, "oolong")
        assert (await wiki.overview())["delay_notice_minutes"] == 15

        embedding.fail = True
        await run_the_worker(client)
        assert await wiki.index_state(tea, page["id"]) == ("queued", True)
        assert not await wiki.delayed_too_long()

        # The threshold counts from the save, 15 minutes by default. The database times the save; the clock is set
        # from the time it is served.
        [version] = (await client.get(f"/hubs/{tea}/pages/{page['id']}/versions", headers=wiki.editor)).json()
        await time_passes(client, to=datetime.fromisoformat(version["created_at"]) + timedelta(minutes=15))
        assert not await wiki.delayed_too_long()
        client.clock.pass_(seconds=1)
        assert await wiki.delayed_too_long()

        # A wiki-wide setting: a change holds from the next reading.
        await setting_set(client, "/admin/indexing-settings", delay_notice_minutes=30)
        assert (await wiki.overview())["delay_notice_minutes"] == 30
        assert not await wiki.delayed_too_long()
        client.clock.pass_(minutes=15)
        assert await wiki.delayed_too_long()

        embedding.fail = False
        await time_passes(client, hours=1)
        await run_the_worker(client)
        assert await wiki.index_state(tea, page["id"]) == ("done", False)
        assert not await wiki.delayed_too_long()


async def test_after_the_model_works_again_hurrying_makes_the_delayed_versions_current_without_waiting_out_the_pause(
    sessions,
):
    embedding = UnreliableEmbedding(size=16)
    async with wiki_client(sessions, embedding=embedding) as client:
        wiki = await _wiki(client)
        tea, coffee = await wiki.hub("Tea"), await wiki.hub("Coffee")
        oolong, arabica = await wiki.create(tea, "oolong"), await wiki.create(coffee, "arabica")
        embedding.fail = True
        await run_the_worker(client)
        client.clock.pass_(minutes=1)
        await run_the_worker(client)
        # Saved after the model went down and not tried yet: due already, not delayed.
        sencha = await wiki.create(tea, "sencha")

        # The model runtime is repaired; the delayed versions wait out their pause of 2 minutes.
        embedding.fail = False
        assert await client.worker.step() is not None
        assert await client.worker.step() is None
        assert await wiki.index_state(tea, oolong["id"]) == ("queued", True)

        hurried = await client.post("/admin/indexing/hurry", headers=wiki.admin)
        assert (hurried.status_code, hurried.json()) == (200, {"hurried": 2})
        await run_the_worker(client)

        assert await wiki.index_state(tea, oolong["id"]) == ("done", False)
        assert await wiki.index_state(coffee, arabica["id"]) == ("done", False)
        assert await wiki.index_state(tea, sencha["id"]) == ("done", False)
        hubs = await wiki.of_hubs()
        assert (hubs["Tea"], hubs["Coffee"]) == (NOTHING, NOTHING)
        viewer = await add_user(client, "viewer@example.com")
        await add_member(client, wiki.token, tea, viewer["id"], "viewer")
        read = await client.get(f"/hubs/{tea}/pages/{oolong['id']}", headers=await signed_in(client, viewer))
        assert read.status_code == 200, read.text


async def test_a_rebuild_in_progress_shows_how_many_versions_are_done_and_how_many_are_left(sessions):
    async with wiki_client(sessions) as client:
        wiki = await _wiki(client)
        tea = await wiki.hub("Tea")
        for content in ("oolong", "sencha", "assam"):
            await wiki.create(tea, content)
        await run_the_worker(client)
        assert (await wiki.of_hubs())["Tea"]["rebuild"] is None

        reindexed = await client.post("/admin/reindex", headers=wiki.admin)
        assert reindexed.status_code == 202, reindexed.text

        assert (await wiki.of_hubs())["Tea"]["rebuild"] == {"done": 0, "left": 3}
        assert (await wiki.of_hubs())["Tea"]["waiting"] == 0
        while (await wiki.of_hubs())["Tea"]["rebuild"] == {"done": 0, "left": 3}:
            assert await client.worker.step() is not None
        assert (await wiki.of_hubs())["Tea"]["rebuild"] == {"done": 1, "left": 2}

        await run_the_worker(client)
        hubs = await wiki.of_hubs()
        assert (hubs["Tea"]["rebuild"], hubs[STARTER_HUB]["rebuild"]) == (None, None)


async def test_a_rebuild_that_failed_for_a_version_does_not_count_it_as_done(sessions):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        wiki = await _wiki(client)
        tea = await wiki.hub("Tea")
        for content in ("oolong", "sencha", "assam"):
            await wiki.create(tea, content)
        await run_the_worker(client)
        reindexed = await client.post("/admin/reindex", headers=wiki.admin)
        assert reindexed.status_code == 202, reindexed.text

        # The text of the first version the rebuild takes cannot be read now: its rebuild fails.
        extractor.fail = True
        while (await wiki.of_hubs())["Tea"]["rebuild"] == {"done": 0, "left": 3}:
            assert await client.worker.step() is not None
        assert (await wiki.of_hubs())["Tea"]["rebuild"] == {"done": 0, "left": 2}

        extractor.fail = False
        assert await client.worker.step() is not None
        assert (await wiki.of_hubs())["Tea"]["rebuild"] == {"done": 1, "left": 1}
