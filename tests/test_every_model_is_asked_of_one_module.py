"""Every model is asked of one module, for a hub and a use, from the providers registered in the configuration (FR-17,
FR-18, docs/adr/0014).

Until hubs have a model policy of their own, every hub uses the installation's defaults: the on-premises provider's
answering and embedding models, and the answering model for the content scan. The wiki over HTTP has the fake registry
of tests/providers.toml, an on-premises provider "local" and a cloud provider "cloud", whose fakes record every text they
are given; the worker is the wiki's second process, which the test steps itself.
"""

import json

from sqlalchemy import select

from course_work.models import Hub as HubRow, PageChunk
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import load_providers
from tests.api import WikiClient, run_the_worker
from tests.fakes import PROVIDERS_FILE
from tests.hubs import HubOverHttp, hub_with_editor
from tests.indexing import OOLONG_PDF

CLOUD_EMBEDDING = {"provider": "cloud", "name": "cloud-embedding"}


async def ask(client: WikiClient, hub: HubOverHttp, question: str) -> list[dict]:
    """Ask in a new chat session of the hub's viewer; the events of the answer."""
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    assert started.status_code == 201, started.text
    answered = await client.post(
        f"/chat/sessions/{started.json()['id']}/messages", headers=hub.viewer, json={"content": question}
    )
    assert answered.status_code == 200, answered.text
    return [json.loads(line[len("data: "):]) for line in answered.text.splitlines() if line.startswith("data: ")]


# ---------- the module ----------


async def test_the_module_gives_each_use_the_installations_default_with_its_provider_name_and_location(sessions):
    model_giver = ModelGiver(load_providers(PROVIDERS_FILE), sessions)
    async with sessions() as session:
        hubs = [HubRow(name="Tea"), HubRow(name="Coffee")]
        session.add_all(hubs)
        await session.commit()
    hub_id, other_hub_id = (hub.id for hub in hubs)

    answering = await model_giver.model(hub_id, Use.answering)
    embedding = await model_giver.model(hub_id, Use.embedding)

    assert (answering.provider, answering.name, answering.location) == ("local", "local-answering", "on_premises")
    assert (embedding.provider, embedding.name, embedding.location) == ("local", "fake-embedding", "on_premises")
    # Clients of the registered models at the provider's address; the answering one, which also scans, at temperature 0.
    assert (answering.model.model, answering.model.base_url) == ("local-answering", "http://127.0.0.1:11434")
    assert (embedding.model.model, embedding.model.base_url) == ("fake-embedding", "http://127.0.0.1:11434")
    assert answering.model.temperature == 0
    # A built client is reused, for any hub.
    assert (await model_giver.model(other_hub_id, Use.answering)).model is answering.model


# ---------- what reaches which provider ----------


async def test_a_question_a_save_and_a_scan_in_any_hub_reach_only_the_on_premises_providers_models(client):
    hub = await hub_with_editor(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await hub.upload(page_id, "notes.pdf", OOLONG_PDF)
    await run_the_worker(client)

    events = await ask(client, hub, "How hot is oolong steeped?")

    assert [e["type"] for e in events] == ["sentence", "done"]
    local = client.providers.local
    assert "Oolong is steeped at 90 degrees" in local.embedding.received
    assert "Oolong is steeped at 90 degrees" in local.scan.asked
    assert "How hot is oolong steeped?" in local.embedding.received
    assert local.answering.received[-1] == "How hot is oolong steeped?"
    assert client.providers.cloud.received == []


async def test_a_passage_records_the_name_its_model_is_registered_under(client):
    hub = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await hub.create("oolong")
    await run_the_worker(client)

    async with client.sessions() as session:
        made_by = set(
            await session.execute(
                select(PageChunk.embedding_provider, PageChunk.embedding_model).where(PageChunk.content == "oolong")
            )
        )
    assert made_by == {("cloud", "cloud-embedding")}


# ---------- a model that fails is never replaced by another provider's ----------


async def test_with_the_answering_model_failing_the_person_is_shown_an_error_and_nothing_goes_to_another_provider(
    client,
):
    hub = await hub_with_editor(client)
    await hub.create("oolong")
    await run_the_worker(client)
    client.providers.local.answering.fail = True

    events = await ask(client, hub, "oolong")

    # No answer began, so no sources were sent.
    assert [e["type"] for e in events] == ["error"]
    assert events[-1]["content"] == "The AI provider returned an error. Please try again."
    assert client.providers.cloud.received == []


async def test_with_the_embedding_model_failing_a_version_waits_and_nothing_goes_to_another_provider(client):
    hub = await hub_with_editor(client)
    client.providers.local.embedding.fail = True
    page_id = await hub.create("oolong")

    attempt = await client.worker.step()

    assert (attempt.state.value, attempt.failure) == ("queued", "embedding provider failed (ConnectionError)")
    assert await hub.states(page_id, hub.editor) == [(1, "queued")]
    assert client.providers.cloud.received == []


async def test_with_the_scans_model_failing_a_version_waits_and_nothing_goes_to_another_provider(client):
    hub = await hub_with_editor(client)
    client.providers.local.scan.fail = True
    page_id = await hub.create("oolong")

    attempt = await client.worker.step()

    assert (attempt.state.value, attempt.failure) == ("queued", "content scan model failed (ConnectionError)")
    assert await hub.states(page_id, hub.editor) == [(1, "queued")]
    assert client.providers.cloud.received == []
