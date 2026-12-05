"""When the wiki starts, a hub's answering model that is no longer in the configuration is replaced by the
installation's default, recorded for each hub as done by the system; a hub whose embedding model is no longer in it is
without its embedding model, the wiki starting with a warning in the log, and is never rebuilt (FR-17, docs/adr/0017).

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
from tests.accounts import sessions_as
from tests.answers import ask_in_hub
from tests.api import run_the_worker, token_of
from tests.fakes import FakeProviders
from tests.hubs import HubOverHttp, create_hub, hub_with_editor
from tests.models import (
    UNAVAILABLE,
    change_models,
    model_change_records,
    models_of,
    refusals_of_a_viewer,
    tea_indexed_by_the_cloud,
)

CLOUD_ANSWERING = {"provider": "cloud", "name": "cloud-answering"}
CLOUD_EMBEDDING = {"provider": "cloud", "name": "cloud-embedding"}


async def _hubs_answering_by_the_cloud(client) -> tuple[HubOverHttp, HubOverHttp]:
    """"Tea" and "Coffee" answer by the cloud's answering model, which they chose by name."""
    tea = await hub_with_editor(client, policy="any_configured_provider")
    token = token_of(tea.admin)
    created = await create_hub(client, token, "Coffee", policy="any_configured_provider")
    coffee = HubOverHttp(client, created["id"], tea.admin, tea.editor, tea.viewer)
    for hub in (tea, coffee):
        changed = await change_models(hub, answering_model=CLOUD_ANSWERING)
        assert changed.status_code == 200, changed.text
    tea.page_id = await tea.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    return tea, coffee


async def _by_the_system(client) -> list[dict]:
    """The security events of model changes done by the system."""
    return [record for record in await model_change_records(client) if record["by"] == "system"]


def _system_records(client, hubs) -> list[dict]:
    return sorted(
        (
            {
                "hub_id": hub.id,
                "setting": "answering_model",
                "before": "cloud/cloud-answering",
                "after": "installation_default",
                "by": "system",
            }
            for hub in hubs
        ),
        key=lambda record: record["hub_id"],
    )


async def test_a_hub_whose_answering_model_left_the_configuration_answers_by_the_default_with_a_record_by_the_system(
    client
):
    tea, coffee = await _hubs_answering_by_the_cloud(client)

    client.providers.unregister("cloud", "cloud-answering")
    await at_start(sessions_as(client.sessions, "api"), client.providers.model_giver, client.clock)

    assert sorted(await _by_the_system(client), key=lambda record: record["hub_id"]) == _system_records(client, (tea, coffee))
    for hub in (tea, coffee):
        assert (await models_of(hub)).json()["answering_model"] == {
            "provider": "local",
            "name": "local-answering",
            "installation_default": True,
        }
    sent = list(client.providers.cloud.received)
    events = await ask_in_hub(client, tea, "Oolong?")
    assert [e["type"] for e in events] == ["sentence", "done"]
    assert "Oolong?" in "\n".join(client.providers.local.answering.received)
    assert client.providers.cloud.received == sent


async def test_a_start_with_every_answering_model_in_the_configuration_changes_and_records_nothing(client):
    tea, coffee = await _hubs_answering_by_the_cloud(client)

    await at_start(sessions_as(client.sessions, "api"), client.providers.model_giver, client.clock)

    assert await _by_the_system(client) == []
    for hub in (tea, coffee):
        assert (await models_of(hub)).json()["answering_model"] == {**CLOUD_ANSWERING, "installation_default": False}


async def test_the_api_and_the_worker_starting_together_replace_each_hubs_answering_model_once(client):
    tea, coffee = await _hubs_answering_by_the_cloud(client)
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
    worker_starting = asyncio.create_task(at_start(sessions_as(client.sessions, "worker"), worker.model_giver, client.clock))
    await asyncio.sleep(0.5)
    release.set()
    await asyncio.gather(api_starting, worker_starting)
    await at_start(sessions_as(client.sessions, "api"), api.model_giver, client.clock)

    assert sorted(await _by_the_system(client), key=lambda record: record["hub_id"]) == _system_records(client, (tea, coffee))


async def test_the_api_starts_by_replacing_the_answering_models_that_left_the_configuration(client):
    tea, coffee = await _hubs_answering_by_the_cloud(client)
    client.providers.unregister("cloud", "cloud-answering")
    app = create_app()
    app.state.sessions = sessions_as(client.sessions, "api")
    app.state.model_giver = client.providers.model_giver
    app.state.now = client.clock

    async with app.router.lifespan_context(app):
        pass

    assert sorted(await _by_the_system(client), key=lambda record: record["hub_id"]) == _system_records(client, (tea, coffee))


async def test_the_wiki_starts_with_a_warning_while_a_hub_is_indexed_by_a_model_no_longer_in_the_configuration(
    client, caplog
):
    hub = await tea_indexed_by_the_cloud(client)
    token = token_of(hub.admin)
    coffee = await create_hub(client, token, "Coffee", policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    # An archived hub counts: it is brought back with the passages it has.
    archived = await client.post(f"/admin/hubs/{coffee['id']}/archive", headers=hub.admin)
    assert archived.status_code == 200, archived.text

    client.providers.unregister("cloud", "cloud-embedding")
    with caplog.at_level(logging.WARNING, logger="course_work.services.at_start"):
        await at_start(sessions_as(client.sessions, "api"), client.providers.model_giver, client.clock)

    assert [(r.levelno, r.getMessage()) for r in caplog.records if r.name == "course_work.services.at_start"] == [
        (
            logging.WARNING,
            'The embedding model "cloud-embedding" of provider "cloud" indexes 2 hubs and is not in the configuration '
            "of providers: no question is taken in them until it is put back, their passages never rebuilt by another "
            "model (docs/adr/0017).",
        )
    ]
    assert await _by_the_system(client) == []
    assert (await models_of(hub)).json()["embedding_model"] == CLOUD_EMBEDDING
    assert await refusals_of_a_viewer(hub) == ((403, UNAVAILABLE), (403, UNAVAILABLE))

    client.providers.restore()
    await at_start(sessions_as(client.sessions, "api"), client.providers.model_giver, client.clock)
    assert [e["type"] for e in await ask_in_hub(client, hub, "Oolong?")] == ["sentence", "done"]


async def test_a_start_with_every_embedding_model_in_the_configuration_warns_of_nothing(client, caplog):
    await tea_indexed_by_the_cloud(client)

    with caplog.at_level(logging.WARNING, logger="course_work.services.at_start"):
        await at_start(sessions_as(client.sessions, "api"), client.providers.model_giver, client.clock)

    assert [r for r in caplog.records if r.name == "course_work.services.at_start"] == []


async def test_the_api_starts_with_a_warning_when_the_default_embedding_model_is_changed_under_hubs_it_indexes(
    client, caplog
):
    hub = await hub_with_editor(client)
    app = create_app()
    app.state.sessions = sessions_as(client.sessions, "api")
    app.state.model_giver = client.providers.model_giver
    app.state.now = client.clock

    client.providers.rename_default_embedding_model("other-embedding")
    with caplog.at_level(logging.WARNING, logger="course_work.services.at_start"):
        async with app.router.lifespan_context(app):
            pass

    # The hubs it indexes: the fixture's and "Tea".
    assert any(
        '"fake-embedding" of provider "local" indexes 2 hubs and' in r.getMessage()
        for r in caplog.records
        if r.name == "course_work.services.at_start" and r.levelno == logging.WARNING
    )
    assert (await models_of(hub)).json()["embedding_model"]["name"] == "fake-embedding"
    read = await client.get(f"/hubs/{hub.id}", headers=hub.viewer)
    assert read.json()["without_embedding_model"] is True

    client.providers.restore()
    await at_start(sessions_as(client.sessions, "api"), client.providers.model_giver, client.clock)
    read = await client.get(f"/hubs/{hub.id}", headers=hub.viewer)
    assert read.json()["without_embedding_model"] is False


async def test_a_version_that_waited_for_its_embedding_model_is_indexed_at_once_after_a_restart_with_it_back(client):
    hub = await tea_indexed_by_the_cloud(client)
    client.providers.unregister("cloud", "cloud-embedding")
    await at_start(sessions_as(client.sessions, "api"), client.providers.model_giver, client.clock)
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    # Tried again and again: the pause has grown to an hour.
    for _ in range(10):
        await run_the_worker(client)
        client.clock.pass_(minutes=1)
    assert await hub.states(hub.page_id, hub.editor) == [(2, "queued"), (1, "done")]

    client.providers.restore()
    await at_start(sessions_as(client.sessions, "api"), client.providers.model_giver, client.clock)
    await run_the_worker(client)

    assert await hub.states(hub.page_id, hub.editor) == [(2, "done"), (1, "done")]
