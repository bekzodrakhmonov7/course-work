"""A hub is under maintenance while another model rebuilds its passages (FR-08, FR-17, docs/adr/0014).

Changing the hub's embedding model, or returning it to "local only" while a cloud model indexes it, writes rebuild
work for every current version of that hub. While a current version of the hub is left with passages by another model
than the hub's, the hub takes no question; it is read and changed as usual, and the maintenance ends on its own.

The hub is used over HTTP; the worker is the wiki's second process, which the test steps itself. The fake registry of
tests/providers.toml has an on-premises provider "local" and a cloud provider "cloud", whose fakes record every text
they are given.
"""

import asyncio
import json

from course_work.models import WorkState
from course_work.services.maintenance import rebuild_hubs_under_maintenance
from course_work.services.search_index import UNREADABLE_PAGE
from tests.api import run_the_worker, wiki_client
from tests.fakes import FakeExtractor
from tests.test_a_hubs_model_policy import CLOUD_ANSWERING, LOCAL_EMBEDDING, _change, _models
from tests.test_every_model_is_asked_of_one_module import ask
from tests.test_index_status import _archive_and_bring_back, _hub
from tests.test_indexing_work import HeldEmbedding

CLOUD_EMBEDDING = {"provider": "cloud", "name": "cloud-embedding"}
PDF = b"%PDF-1.4\n|darjeeling"


async def _refusal_of_a_new_chat_session(hub) -> tuple[int, str | None]:
    started = await hub.client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    return started.status_code, started.json().get("detail")


async def _rebuilds(hub) -> dict[str, dict | None]:
    """How far a rebuild has come in each hub, by name, as the indexing overview shows it."""
    overview = await hub.client.get("/admin/indexing", headers=hub.admin)
    assert overview.status_code == 200, overview.text
    return {entry["name"]: entry["rebuild"] for entry in overview.json()["hubs"]}


async def test_changing_the_embedding_model_puts_the_hub_under_maintenance_and_rebuilds_its_current_versions_only(
    client,
):
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await hub.create("Sencha is steeped at 70 degrees")
    await run_the_worker(client)

    changed = await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)

    assert changed.status_code == 200, changed.text
    assert (changed.json()["embedding_model"], changed.json()["maintenance"]) == (
        CLOUD_EMBEDDING,
        {"rebuilt": 0, "left": 2},
    )
    assert (await _models(hub)).json()["maintenance"] == {"rebuilt": 0, "left": 2}
    # The starter hub of the first system administrator has a current version too, and no rebuild.
    assert await _rebuilds(hub) == {"Starter Hub": None, "Tea": {"done": 0, "left": 2}}
    await run_the_worker(client)
    assert sorted(client.providers.cloud.embedding.received) == [
        "Oolong is steeped at 90 degrees",
        "Sencha is steeped at 70 degrees",
    ]
    assert (await _models(hub)).json()["maintenance"] is None


async def test_moving_to_another_providers_model_of_the_same_name_puts_the_hub_under_maintenance(client):
    client.providers.rename_default_embedding_model("cloud-embedding")
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)

    changed = await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)

    assert changed.json()["maintenance"] == {"rebuilt": 0, "left": 1}
    assert await _refusal_of_a_new_chat_session(hub) == (403, "Hub is under maintenance")
    await run_the_worker(client)
    assert (await _models(hub)).json()["maintenance"] is None
    assert client.providers.cloud.embedding.received == ["Oolong is steeped at 90 degrees"]


async def test_every_member_reads_on_the_hub_whether_it_is_under_maintenance_until_the_last_version_is_rebuilt(client):
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)

    async def said() -> list[bool]:
        read = [await client.get(f"/hubs/{hub.id}", headers=who) for who in (hub.viewer, hub.editor, hub.admin)]
        assert all(r.status_code == 200 for r in read), [r.text for r in read]
        return [r.json()["under_maintenance"] for r in read]

    assert await said() == [False, False, False]
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    assert await said() == [True, True, True]
    await run_the_worker(client)
    assert await said() == [False, False, False]


async def _hub_with_a_chat_session(client):
    """A hub with a page indexed by the on-premises model, and a chat session its viewer started: `hub.session_id`."""
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    assert started.status_code == 201, started.text
    hub.session_id = started.json()["id"]
    return hub


async def _refusals(hub) -> tuple:
    """What the hub's viewer is answered for a new chat session and for a question in the one started earlier."""
    client = hub.client
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    asked = await client.post(f"/chat/sessions/{hub.session_id}/messages", headers=hub.viewer, json={"content": "?"})
    return (started.status_code, started.json()["detail"]), (asked.status_code, asked.json()["detail"])


async def test_a_question_and_a_new_chat_session_in_a_hub_under_maintenance_are_refused_and_nothing_is_sent(client):
    hub = await _hub_with_a_chat_session(client)
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)

    refused = await _refusals(hub)

    assert refused == ((403, "Hub is under maintenance"), (403, "Hub is under maintenance"))
    assert client.providers.cloud.received == []
    assert "?" not in client.providers.local.received


async def test_an_answer_that_is_arriving_stops_with_its_note_when_the_hub_goes_under_maintenance_and_is_not_kept(
    client,
):
    hub = await _hub_with_a_chat_session(client)

    async def changing_the_embedding_model():
        changed = await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
        assert changed.status_code == 200, changed.text

    client.providers.local.answering.answer = ["First", changing_the_embedding_model, " second"]
    answered = await client.post(
        f"/chat/sessions/{hub.session_id}/messages", headers=hub.viewer, json={"content": "Oolong?"}
    )

    events = [json.loads(line[len("data: "):]) for line in answered.text.splitlines() if line.startswith("data: ")]
    assert [(e["type"], e.get("content")) for e in events[1:]] == [
        ("token", "First"),
        ("error", "Hub is under maintenance"),
    ]
    kept = await client.get(f"/chat/sessions/{hub.session_id}", headers=hub.viewer)
    assert [m["role"] for m in kept.json()["messages"]] == ["user"]


async def test_in_an_archived_hub_under_maintenance_the_refusal_is_that_the_hub_is_archived(client):
    hub = await _hub_with_a_chat_session(client)
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)

    async def while_archived():
        assert await _refusals(hub) == ((403, "Hub is archived"), (403, "Hub is archived"))

    await _archive_and_bring_back(hub, while_archived)


async def test_a_hub_under_maintenance_is_read_and_changed_and_a_save_made_meanwhile_becomes_current_by_the_new_model(
    client,
):
    hub = await _hub(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)

    read = await hub.page(page_id, hub.viewer)
    await hub.save(page_id, "Sencha is steeped at 70 degrees")
    uploaded = await hub.upload(page_id, "notes.pdf", PDF)

    assert read["content"] == "Oolong is steeped at 90 degrees"
    await run_the_worker(client)
    assert await hub.states(page_id, hub.editor) == [(2, "done"), (1, "done")]
    assert await hub.attachment_states(page_id, uploaded["id"], hub.editor) == [(1, "done")]
    assert (await hub.page(page_id, hub.viewer))["content"] == "Sencha is steeped at 70 degrees"
    assert {"Sencha is steeped at 70 degrees", "darjeeling"} <= set(client.providers.cloud.embedding.received)
    assert "Sencha is steeped at 70 degrees" not in client.providers.local.embedding.received


async def test_a_save_embedded_by_the_old_model_as_the_hub_changes_its_model_is_tried_again_by_the_new_one(sessions):
    embedding = HeldEmbedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("Oolong is steeped at 90 degrees")
        await run_the_worker(client)
        await hub.save(page_id, "Sencha is steeped at 70 degrees")
        embedding.hold()
        indexing = asyncio.create_task(client.worker.step())
        await asyncio.wait_for(embedding.asked.wait(), 10)

        await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
        embedding.answer.set()

        assert (await indexing).state == WorkState.queued
        client.clock.pass_(hours=1)
        await run_the_worker(client)
        assert (await _models(hub)).json()["maintenance"] is None
        assert await hub.states(page_id, hub.editor) == [(2, "done"), (1, "done")]
        assert "Sencha is steeped at 70 degrees" in client.providers.cloud.embedding.received


async def test_when_the_last_version_is_rebuilt_the_hub_takes_questions_again_answered_from_the_new_models_passages(
    client,
):
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await hub.create("Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)

    await client.worker.step()
    assert (await _models(hub)).json()["maintenance"] == {"rebuilt": 1, "left": 1}
    assert await _refusal_of_a_new_chat_session(hub) == (403, "Hub is under maintenance")
    await client.worker.step()
    events = await ask(client, hub, "How hot is oolong steeped?")

    assert (await _models(hub)).json()["maintenance"] is None
    assert [e["type"] for e in events] == ["sources", "token", "done"]
    assert "Oolong is steeped at 90 degrees" in client.providers.local.answering.received[0]
    assert client.providers.cloud.embedding.received[-1] == "How hot is oolong steeped?"
    assert "How hot is oolong steeped?" not in client.providers.local.embedding.received


async def test_choosing_another_embedding_model_during_maintenance_starts_the_rebuild_again(client):
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await hub.create("Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await client.worker.step()
    [rebuilt_by_the_cloud] = client.providers.cloud.embedding.received
    client.providers.local.embedding.received.clear()

    changed = await _change(hub, embedding_model=LOCAL_EMBEDDING)

    # The version the cloud model rebuilt is left now, and the other is by the hub's model again.
    assert changed.json()["maintenance"] == {"rebuilt": 1, "left": 1}
    assert await _refusal_of_a_new_chat_session(hub) == (403, "Hub is under maintenance")
    await run_the_worker(client)
    assert (await _models(hub)).json()["maintenance"] is None
    assert client.providers.cloud.embedding.received == [rebuilt_by_the_cloud]
    assert rebuilt_by_the_cloud in client.providers.local.embedding.received


async def test_with_the_new_model_unavailable_the_hub_stays_under_maintenance_and_its_work_waits(client):
    hub = await _hub(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    client.providers.cloud.embedding.fail = True
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await hub.save(page_id, "Sencha is steeped at 70 degrees")

    await run_the_worker(client)
    client.clock.pass_(hours=2)
    await run_the_worker(client)

    assert (await _models(hub)).json()["maintenance"] == {"rebuilt": 0, "left": 1}
    assert await hub.states(page_id, hub.editor) == [(2, "queued"), (1, "done")]
    assert await _refusal_of_a_new_chat_session(hub) == (403, "Hub is under maintenance")

    client.providers.cloud.embedding.fail = False
    client.clock.pass_(hours=2)
    await run_the_worker(client)
    assert (await _models(hub)).json()["maintenance"] is None
    assert await hub.states(page_id, hub.editor) == [(2, "done"), (1, "done")]


async def test_a_version_whose_rebuild_fails_for_good_ends_the_maintenance_and_shows_as_failed_until_tried_again(
    sessions,
):
    extractor = FakeExtractor()
    async with wiki_client(sessions, extractor=extractor) as client:
        hub = await _hub(client)
        page_id = await hub.create("Oolong is steeped at 90 degrees")
        await run_the_worker(client)
        await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
        # As a converter that can no longer read the text.
        extractor.fail = True

        await run_the_worker(client)

        assert (await _models(hub)).json()["maintenance"] is None
        assert (await _refusal_of_a_new_chat_session(hub))[0] == 201
        status = (await hub.page(page_id, hub.editor))["index_status"]
        assert (status["state"], status["reason"]) == ("failed", UNREADABLE_PAGE)
        listed = (await client.get(f"/hubs/{hub.id}/needs-attention", headers=hub.admin)).json()
        assert [(entry["version_id"], entry["state"]) for entry in listed] == [(status["version_id"], "failed")]
        # Its old passages are by the model the hub left, and no search finds them: the question ends "not found".
        assert [e["type"] for e in await ask(client, hub, "How hot is oolong steeped?")] == ["token", "done"]
        assert client.providers.local.answering.received == []
        # A later start of the worker writes no rebuild for it again.
        async with client.sessions() as session:
            assert await rebuild_hubs_under_maintenance(session, client.providers.model_giver, client.clock()) == []

        extractor.fail = False
        tried = await client.post(
            f"/hubs/{hub.id}/pages/{page_id}/versions/{status['version_id']}/try-again", headers=hub.editor
        )
        assert tried.status_code == 200, tried.text
        await run_the_worker(client)
        assert (await hub.page(page_id, hub.editor))["index_status"]["state"] == "done"
        assert "Oolong is steeped at 90 degrees" in client.providers.cloud.embedding.received


async def test_returning_to_local_only_from_a_cloud_embedding_model_puts_the_hub_under_maintenance_and_sends_nothing_more(
    client,
):
    hub = await _hub(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await run_the_worker(client)
    # Work of the hub that waits when it returns.
    await hub.save(page_id, "Sencha is steeped at 70 degrees")
    sent = list(client.providers.cloud.received)

    returned = await _change(hub, policy="local_only")

    assert (returned.json()["embedding_model"], returned.json()["maintenance"]) == (
        LOCAL_EMBEDDING,
        {"rebuilt": 0, "left": 1},
    )
    assert await _refusal_of_a_new_chat_session(hub) == (403, "Hub is under maintenance")
    await run_the_worker(client)
    events = await ask(client, hub, "Sencha?")
    assert [e["type"] for e in events] == ["sources", "token", "done"]
    assert "Sencha is steeped at 70 degrees" in client.providers.local.embedding.received
    assert client.providers.cloud.received == sent


async def test_returning_to_local_only_from_a_local_embedding_model_puts_no_hub_under_maintenance(client):
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)

    returned = await _change(hub, policy="local_only")

    assert returned.json()["maintenance"] is None
    assert await _rebuilds(hub) == {"Starter Hub": None, "Tea": None}
    assert [e["type"] for e in await ask(client, hub, "Oolong?")] == ["sources", "token", "done"]


async def test_the_indexing_overview_shows_the_hubs_under_maintenance_with_counts_and_nothing_of_their_content(client):
    hub = await _hub(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await hub.upload(page_id, "notes.pdf", PDF)
    await run_the_worker(client)
    await _change(hub, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await client.worker.step()

    overview = await client.get("/admin/indexing", headers=hub.admin)

    assert {entry["name"]: entry["maintenance"] for entry in overview.json()["hubs"]} == {
        "Starter Hub": None,
        "Tea": {"rebuilt": 1, "left": 1},
    }
    for content in ("Notes", "Oolong", "notes.pdf", "darjeeling"):
        assert content not in overview.text


async def test_rebuilding_the_whole_wiki_puts_no_hub_under_maintenance(client):
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)

    reindexed = await client.post("/admin/reindex", headers=hub.admin)

    assert reindexed.status_code == 202, reindexed.text
    assert (await _models(hub)).json()["maintenance"] is None
    assert [e["type"] for e in await ask(client, hub, "Oolong?")] == ["sources", "token", "done"]
