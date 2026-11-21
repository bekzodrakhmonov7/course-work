"""When the wiki starts, a hub's answering model that is no longer in the configuration is replaced by the
installation's default, recorded for each hub as done by the system; a hub whose embedding model is no longer in it is
without its embedding model and is never rebuilt (FR-17, docs/adr/0017).

The API and the worker each start by calling `at_start`, over the same database; the replacement happens once. A
restart with another configuration is the fake registry's (`client.providers.unregister`) followed by `at_start`.
tests/providers.toml has an on-premises provider "local" and a cloud provider "cloud", whose fakes record every text
they are given.
"""

import asyncio
import logging
from contextlib import asynccontextmanager

from course_work.main import create_app
from course_work.services.at_start import at_start
from tests.api import run_the_worker
from tests.fakes import FakeProviders
from tests.hubs import create_hub
from tests.test_a_hub_without_its_embedding_model import UNAVAILABLE, _refusals, _tea
from tests.test_a_hubs_model_policy import _change, _models, _records
from tests.test_every_model_is_asked_of_one_module import ask
from tests.test_index_status import Hub as HubOverHttp, _hub

CLOUD_ANSWERING = {"provider": "cloud", "name": "cloud-answering"}
CLOUD_EMBEDDING = {"provider": "cloud", "name": "cloud-embedding"}


async def _hubs_answering_by_the_cloud(client) -> tuple[HubOverHttp, HubOverHttp]:
    """"Tea" and "Coffee" answer by the cloud's answering model, which they chose by name."""
    tea = await _hub(client, policy="any_configured_provider")
    token = tea.admin["Authorization"].removeprefix("Bearer ")
    created = await create_hub(client, token, "Coffee", policy="any_configured_provider")
    coffee = HubOverHttp(client, created["id"], tea.admin, tea.editor, tea.viewer)
    for hub in (tea, coffee):
        changed = await _change(hub, answering_model=CLOUD_ANSWERING)
        assert changed.status_code == 200, changed.text
    tea.page_id = await tea.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    return tea, coffee


def _system_records(client, hubs) -> list[dict]:
    at = client.clock.now.isoformat()
    return sorted(
        (
            {
                "hub_id": hub.id,
                "setting": "answering_model",
                "before": "cloud/cloud-answering",
                "after": "installation_default",
                "by": "system",
                "at": at,
            }
            for hub in hubs
        ),
        key=lambda record: record["hub_id"],
    )


async def test_a_hub_whose_answering_model_left_the_configuration_answers_by_the_default_with_a_record_by_the_system(
    client, caplog
):
    tea, coffee = await _hubs_answering_by_the_cloud(client)
    caplog.set_level(logging.WARNING)
    caplog.clear()

    client.providers.unregister("cloud", "cloud-answering")
    await at_start(client.sessions, client.providers.model_giver, client.clock)

    assert sorted(_records(caplog), key=lambda record: record["hub_id"]) == _system_records(client, (tea, coffee))
    for hub in (tea, coffee):
        assert (await _models(hub)).json()["answering_model"] == {
            "provider": "local",
            "name": "local-answering",
            "installation_default": True,
        }
    sent = list(client.providers.cloud.received)
    events = await ask(client, tea, "Oolong?")
    assert [e["type"] for e in events] == ["token", "sources", "done"]
    assert "Oolong?" in "\n".join(client.providers.local.answering.received)
    assert client.providers.cloud.received == sent


async def test_a_start_with_every_answering_model_in_the_configuration_changes_and_records_nothing(client, caplog):
    tea, coffee = await _hubs_answering_by_the_cloud(client)
    caplog.set_level(logging.WARNING)
    caplog.clear()

    await at_start(client.sessions, client.providers.model_giver, client.clock)

    assert _records(caplog) == []
    for hub in (tea, coffee):
        assert (await _models(hub)).json()["answering_model"] == {**CLOUD_ANSWERING, "installation_default": False}


async def test_the_api_and_the_worker_starting_together_replace_each_hubs_answering_model_once(client, caplog):
    tea, coffee = await _hubs_answering_by_the_cloud(client)
    caplog.set_level(logging.WARNING)
    caplog.clear()
    # Each process reads the configuration itself.
    api, worker = FakeProviders(client.sessions), FakeProviders(client.sessions)
    for process in (api, worker):
        process.unregister("cloud", "cloud-answering")
    committing, release = asyncio.Event(), asyncio.Event()

    @asynccontextmanager
    async def held_before_its_commit():
        """The API's database, whose start waits to commit until the worker has started too."""
        async with client.sessions() as session:
            commit = session.commit

            async def held_commit():
                committing.set()
                await release.wait()
                await commit()

            session.commit = held_commit
            yield session

    api_starting = asyncio.create_task(at_start(held_before_its_commit, api.model_giver, client.clock))
    await committing.wait()
    worker_starting = asyncio.create_task(at_start(client.sessions, worker.model_giver, client.clock))
    await asyncio.sleep(0.5)
    release.set()
    await asyncio.gather(api_starting, worker_starting)
    await at_start(client.sessions, api.model_giver, client.clock)

    assert sorted(_records(caplog), key=lambda record: record["hub_id"]) == _system_records(client, (tea, coffee))


async def test_the_api_starts_by_replacing_the_answering_models_that_left_the_configuration(client, caplog):
    tea, coffee = await _hubs_answering_by_the_cloud(client)
    caplog.set_level(logging.WARNING)
    caplog.clear()
    client.providers.unregister("cloud", "cloud-answering")
    app = create_app()
    app.state.sessions = client.sessions
    app.state.model_giver = client.providers.model_giver
    app.state.now = client.clock

    async with app.router.lifespan_context(app):
        pass

    assert sorted(_records(caplog), key=lambda record: record["hub_id"]) == _system_records(client, (tea, coffee))


async def test_a_hub_whose_embedding_model_left_the_configuration_is_without_it_and_back_after_a_restart_unrebuilt(
    client, caplog
):
    hub = await _tea(client)
    embedded = list(client.providers.local.embedding.received)
    caplog.set_level(logging.WARNING)
    caplog.clear()

    client.providers.unregister("cloud", "cloud-embedding")
    await at_start(client.sessions, client.providers.model_giver, client.clock)
    await run_the_worker(client)

    assert await _refusals(hub) == ((403, UNAVAILABLE), (403, UNAVAILABLE))
    assert (await _models(hub)).json()["embedding_model"] == CLOUD_EMBEDDING
    assert _records(caplog) == []

    client.providers.restore()
    await at_start(client.sessions, client.providers.model_giver, client.clock)
    await run_the_worker(client)
    events = await ask(client, hub, "Oolong?")

    assert [e["type"] for e in events] == ["token", "sources", "done"]
    # Nothing of the hub was embedded by another model.
    assert [t for t in client.providers.local.embedding.received if "Oolong" in t] == [
        t for t in embedded if "Oolong" in t
    ]
