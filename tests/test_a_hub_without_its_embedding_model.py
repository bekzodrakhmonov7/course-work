"""A hub is without its embedding model while that model is unavailable: its provider is switched off, or the model is
no longer in the installation's configuration (FR-17, GLOSSARY "Hub without its embedding model"). The wiki starts with
the model gone from the configuration, warning of it in the log (tests/test_at_start.py).

It is read and changed as usual and takes no question; versions saved meanwhile wait unscanned, as with any
transient failure, the versions before them staying current with their passages (FR-08). It ends on its own when the model is available again; its passages are never
rebuilt by another model.

The hub is used over HTTP; the worker is the wiki's second process, which the test steps itself. The fake registry of
tests/providers.toml has an on-premises provider "local" and a cloud provider "cloud", whose fakes record every text
they are given. "Tea" is indexed by the cloud's embedding model and answers on-premises.
"""

import json

import pytest

from course_work.models import Hub as HubRow, ModelPolicy
from course_work.services.rag.ai_retrieval import unmarked
from tests.api import run_the_worker, time_passes
from tests.fakes import FakeProviders
from tests.test_every_model_is_asked_of_one_module import ask
from tests.test_index_status import _archive_and_bring_back, _hub

CLOUD_EMBEDDING = {"provider": "cloud", "name": "cloud-embedding"}
UNAVAILABLE = "The hub's search is unavailable: a system administrator can restore it"


# ---------- the module that gives a model ----------


@pytest.mark.parametrize(
    "embedding, switched_off, unregistered, without",
    [
        (("local", "fake-embedding"), (), None, False),
        (("local", "fake-embedding"), ("cloud",), None, False),
        (("local", "fake-embedding"), (), ("local", "fake-embedding"), True),
        (("cloud", "cloud-embedding"), (), None, False),
        (("cloud", "cloud-embedding"), ("cloud",), None, True),
        (("cloud", "cloud-embedding"), (), ("cloud", "cloud-embedding"), True),
        (("cloud", "cloud-embedding"), (), ("cloud", "cloud-answering"), False),
    ],
)
async def test_the_module_says_whether_a_hub_is_without_its_embedding_model(
    sessions, embedding, switched_off, unregistered, without
):
    providers = FakeProviders(sessions)
    if unregistered:
        providers.unregister(*unregistered)
    hub = HubRow(
        model_policy=ModelPolicy.any_configured_provider, embedding_provider=embedding[0], embedding_model=embedding[1]
    )

    assert providers.model_giver.is_without_embedding_model(hub, frozenset(switched_off)) is without


# ---------- over HTTP ----------


async def _tea(client):
    """"Tea", indexed by the cloud, with a page indexed and a chat session its viewer started: `hub.session_id`."""
    hub = await _hub(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    hub.page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    assert started.status_code == 201, started.text
    hub.session_id = started.json()["id"]
    return hub


async def _switch(hub, how: str) -> None:
    switched = await hub.client.post(f"/admin/providers/cloud/switch-{how}", headers=hub.admin)
    assert switched.status_code == 200, switched.text


async def _refusals(hub) -> tuple:
    """What the hub's viewer is answered for a new chat session and for a question in the one started earlier."""
    client = hub.client
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    asked = await client.post(f"/chat/sessions/{hub.session_id}/messages", headers=hub.viewer, json={"content": "?"})
    return (started.status_code, started.json()["detail"]), (asked.status_code, asked.json()["detail"])


async def _said(hub) -> list[bool]:
    """Whether the hub is without its embedding model, as each of its members reads the hub."""
    read = [await hub.client.get(f"/hubs/{hub.id}", headers=who) for who in (hub.viewer, hub.editor, hub.admin)]
    assert all(r.status_code == 200 for r in read), [r.text for r in read]
    return [r.json()["without_embedding_model"] for r in read]


async def test_with_its_provider_switched_off_the_hub_refuses_a_question_and_a_chat_session_and_sends_nothing(client):
    hub = await _tea(client)
    await _switch(hub, "off")
    sent = list(client.providers.cloud.received)

    refused = await _refusals(hub)

    assert refused == ((403, UNAVAILABLE), (403, UNAVAILABLE))
    assert client.providers.cloud.received == sent
    assert "?" not in client.providers.local.received


async def test_with_its_model_no_longer_in_the_configuration_the_hub_refuses_a_question_until_it_is_back(client):
    hub = await _tea(client)

    client.providers.unregister("cloud", "cloud-embedding")
    refused = await _refusals(hub)
    client.providers.restore()

    assert refused == ((403, UNAVAILABLE), (403, UNAVAILABLE))
    assert [e["type"] for e in await ask(client, hub, "Oolong?")] == ["token", "sources", "done"]


async def test_every_member_reads_on_the_hub_whether_it_is_without_its_embedding_model_until_it_is_back(client):
    hub = await _tea(client)
    assert await _said(hub) == [False, False, False]

    await _switch(hub, "off")
    assert await _said(hub) == [True, True, True]
    await _switch(hub, "on")
    assert await _said(hub) == [False, False, False]
    client.providers.unregister("cloud", "cloud-embedding")
    assert await _said(hub) == [True, True, True]


async def test_an_answer_that_is_arriving_stops_with_the_sentence_when_the_hub_loses_its_embedding_model(client):
    hub = await _tea(client)

    async def switching_off():
        await _switch(hub, "off")

    client.providers.local.answering.answer = ["First", switching_off, " second"]
    answered = await client.post(
        f"/chat/sessions/{hub.session_id}/messages", headers=hub.viewer, json={"content": "Oolong?"}
    )

    events = [json.loads(line[len("data: "):]) for line in answered.text.splitlines() if line.startswith("data: ")]
    assert [(e["type"], e.get("content")) for e in events] == [("token", "First"), ("error", UNAVAILABLE)]
    kept = await client.get(f"/chat/sessions/{hub.session_id}", headers=hub.viewer)
    assert [m["role"] for m in kept.json()["messages"]] == ["user"]


async def test_its_chat_sessions_are_still_read_renamed_and_deleted(client):
    hub = await _tea(client)
    assert [e["type"] for e in await ask(client, hub, "Oolong?")] == ["token", "sources", "done"]
    listed = await client.get("/chat/sessions", headers=hub.viewer, params={"hub_id": hub.id})
    asked_in = next(s["id"] for s in listed.json() if s["id"] != hub.session_id)
    await _switch(hub, "off")

    read = await client.get(f"/chat/sessions/{asked_in}", headers=hub.viewer)
    renamed = await client.patch(f"/chat/sessions/{asked_in}", headers=hub.viewer, json={"title": "Oolong"})
    deleted = await client.delete(f"/chat/sessions/{hub.session_id}", headers=hub.viewer)

    assert read.status_code == 200, read.text
    assert [m["role"] for m in read.json()["messages"]] == ["user", "assistant"]
    assert (renamed.status_code, renamed.json()["title"]) == (200, "Oolong")
    assert deleted.status_code == 204, deleted.text
    left = await client.get("/chat/sessions", headers=hub.viewer, params={"hub_id": hub.id})
    assert [s["id"] for s in left.json()] == [asked_in]


async def test_in_an_archived_hub_without_its_embedding_model_the_refusal_is_that_the_hub_is_archived(client):
    hub = await _tea(client)
    await _switch(hub, "off")

    async def while_archived():
        assert await _refusals(hub) == ((403, "Hub is archived"), (403, "Hub is archived"))

    await _archive_and_bring_back(hub, while_archived)


PDF = b"%PDF-1.4\n|darjeeling"


async def test_versions_saved_meanwhile_wait_unscanned_without_failing_the_earlier_staying_current(client):
    hub = await _tea(client)
    await _switch(hub, "off")
    sent = list(client.providers.cloud.received)

    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    uploaded = await hub.upload(hub.page_id, "notes.pdf", PDF)
    # Tried again and again, for days.
    for _ in range(30):
        await run_the_worker(client)
        await time_passes(client, hours=2)

    assert (await hub.page(hub.page_id, hub.viewer))["content"] == "Oolong is steeped at 90 degrees"
    assert await hub.states(hub.page_id, hub.editor) == [(2, "queued"), (1, "done")]
    assert await hub.attachment_states(hub.page_id, uploaded["id"], hub.editor) == [(1, "queued")]
    newest_page = (await hub.versions(hub.page_id, hub.editor))[0]["index_status"]
    newest_file = (await hub.attachment_versions(hub.page_id, uploaded["id"], hub.editor))[0]["index_status"]
    for status in (newest_page, newest_file):
        assert status["delayed"] is True
    # Not scanned while they wait: the scan's model is asked once the embedding model is back.
    assert "Sencha is steeped at 70 degrees" not in client.providers.local.scan.asked
    assert client.providers.cloud.received == sent
    # Never by another model.
    assert "Sencha is steeped at 70 degrees" not in client.providers.local.embedding.received
    assert await _refusals(hub) == ((403, UNAVAILABLE), (403, UNAVAILABLE))


async def test_once_its_provider_is_switched_on_the_waiting_passages_are_indexed_and_questions_taken_with_no_one_acting(
    client,
):
    hub = await _tea(client)
    await _switch(hub, "off")
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    await hub.upload(hub.page_id, "notes.pdf", PDF)
    await run_the_worker(client)

    await _switch(hub, "on")
    await time_passes(client, hours=2)
    await run_the_worker(client)
    events = await ask(client, hub, "How hot is sencha steeped?")

    assert {"Sencha is steeped at 70 degrees", "darjeeling"} <= set(client.providers.cloud.embedding.received)
    # Scanned once, when it could be indexed: the attempts while it waited asked no scan.
    assert [text for text in client.providers.local.scan.asked if "Sencha" in text] == ["Sencha is steeped at 70 degrees"]
    assert [e["type"] for e in events] == ["token", "sources", "done"]
    prompt = unmarked("\n".join(client.providers.local.answering.received))
    assert "Sencha is steeped at 70 degrees" in prompt
    assert "Oolong" not in prompt


async def test_once_its_model_is_back_in_the_configuration_the_waiting_passages_are_indexed(client):
    hub = await _tea(client)
    client.providers.unregister("cloud", "cloud-embedding")
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    assert (await hub.page(hub.page_id, hub.viewer))["content"] == "Oolong is steeped at 90 degrees"

    client.providers.restore()
    await time_passes(client, hours=2)
    await run_the_worker(client)

    assert "Sencha is steeped at 70 degrees" in client.providers.cloud.embedding.received
    assert "Sencha is steeped at 70 degrees" not in client.providers.local.embedding.received
    assert [e["type"] for e in await ask(client, hub, "Sencha?")] == ["token", "sources", "done"]
    assert (await hub.page(hub.page_id, hub.viewer))["content"] == "Sencha is steeped at 70 degrees"


async def test_the_indexing_overview_says_which_hub_is_without_its_embedding_model_and_nothing_of_its_content(client):
    hub = await _tea(client)
    await _switch(hub, "off")
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)

    overview = await client.get("/admin/indexing", headers=hub.admin)

    assert overview.status_code == 200, overview.text
    assert {e["name"]: e["without_embedding_model"] for e in overview.json()["hubs"]} == {
        "Starter Hub": False,
        "Tea": True,
    }
    for content in ("Notes", "Sencha", "Oolong"):
        assert content not in overview.text


async def test_once_its_provider_is_switched_on_the_waiting_passages_are_due_at_once_whatever_their_pause(client):
    hub = await _tea(client)
    await _switch(hub, "off")
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    # Tried again until the pause is the longest.
    for _ in range(12):
        await run_the_worker(client)
        await time_passes(client, hours=1)
    await run_the_worker(client)

    await _switch(hub, "on")
    await run_the_worker(client)

    assert "Sencha is steeped at 70 degrees" in client.providers.cloud.embedding.received
    assert (await hub.versions(hub.page_id, hub.editor))[0]["index_status"]["state"] == "done"


async def test_the_indexing_overview_counts_the_versions_saved_meanwhile_as_delayed_until_they_are_indexed(client):
    hub = await _tea(client)
    await _switch(hub, "off")
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    await hub.upload(hub.page_id, "notes.pdf", PDF)
    await run_the_worker(client)
    await run_the_worker(client)

    async def tea() -> tuple:
        overview = await client.get("/admin/indexing", headers=hub.admin)
        assert overview.status_code == 200, overview.text
        (entry,) = (e for e in overview.json()["hubs"] if e["name"] == "Tea")
        return entry["waiting"], entry["delayed"], entry["delay_reasons"], entry["rebuild"]

    assert await tea() == (2, 2, [{"reason": "the hub's embedding model is unavailable", "versions": 2}], None)
    await _switch(hub, "on")
    await run_the_worker(client)
    assert await tea() == (0, 0, [], None)


async def test_a_page_saved_meanwhile_answers_from_its_previous_version_until_the_new_one_is_indexed(client):
    """No gap with neither version (FR-08): once the model is back, questions are taken before the worker has run."""
    hub = await _tea(client)
    client.providers.unregister("cloud", "cloud-embedding")
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    assert (await hub.page(hub.page_id, hub.viewer))["content"] == "Oolong is steeped at 90 degrees"

    client.providers.restore()
    await ask(client, hub, "How hot is it steeped?")

    prompt = unmarked("\n".join(client.providers.local.answering.received))
    assert "Oolong is steeped at 90 degrees" in prompt
    assert "Sencha" not in prompt
