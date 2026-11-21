"""Hubs indexed by another model are rebuilt at the first start (FR-17, FR-18, docs/adr/0014).

After the migration that gave every hub "local only" with the installation's defaults, a hub's passages were made by
whatever model the installation used before. When the worker starts, it writes rebuild work for every hub under
maintenance that has none waiting; the hub takes questions again once the worker has rebuilt it, with no one acting.

The wiki is used over HTTP, and the test starts and steps the worker itself. The installation's default embedding
model is renamed to stand for the restart with another model (`FakeProviders.rename_default_embedding_model`), and the
hubs that named the old default name the new one, as the migration that names every hub's embedding model leaves them
(`_upgraded`). The database the migration leaves is in tests/test_migrations.py.
"""

from sqlalchemy import update

from course_work.models import Hub as HubRow
from course_work.services.maintenance import rebuild_hubs_under_maintenance
from tests.api import WikiClient, run_the_worker
from tests.hubs import create_hub
from tests.test_a_hub_under_maintenance import _refusal_of_a_new_chat_session
from tests.test_a_hubs_model_policy import CLOUD_EMBEDDING
from tests.test_every_model_is_asked_of_one_module import ask
from tests.test_index_status import Hub, _hub


async def _start_the_worker(client: WikiClient) -> list:
    """What the worker does when it starts, before it takes work; the hubs it wrote rebuild work for."""
    async with client.sessions() as session:
        started = await rebuild_hubs_under_maintenance(session, client.providers.model_giver, client.clock())
        await session.commit()
    return started


async def _other_hub(tea: Hub, name: str, **models) -> Hub:
    """Another hub of Tea's hub administrator, who also writes its pages, created with `models`."""
    created = await create_hub(tea.client, tea.admin["Authorization"].split()[1], name, **models)
    return Hub(tea.client, created["id"], tea.admin, tea.admin, tea.admin)


async def _upgraded(client: WikiClient, new_default: str) -> None:
    """Restarted with `new_default` as the installation's default embedding model, after the migration that names it in
    every hub that followed the default: the passages of those hubs are by a model no hub uses now."""
    client.providers.rename_default_embedding_model(new_default)
    async with client.sessions() as session:
        await session.execute(update(HubRow).where(HubRow.embedding_provider == "local").values(embedding_model=new_default))
        await session.commit()
    client.providers.local.embedding.received.clear()


async def _overview(hub: Hub) -> dict[str, tuple]:
    """How far a rebuild and a maintenance have come in each hub, by name, as the indexing overview shows them."""
    overview = await hub.client.get("/admin/indexing", headers=hub.admin)
    assert overview.status_code == 200, overview.text
    return {entry["name"]: (entry["rebuild"], entry["maintenance"]) for entry in overview.json()["hubs"]}


async def test_at_the_first_start_a_hub_indexed_by_another_model_is_rebuilt_and_then_takes_questions_with_no_one_acting(
    client,
):
    tea = await _hub(client)
    await tea.create("Oolong is steeped at 90 degrees")
    coffee = await _other_hub(tea, "Coffee", policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await coffee.create("Espresso is pressed at 9 bar")
    await _other_hub(tea, "Empty")
    await run_the_worker(client)
    # Restarted with another default: the passages of Tea and the starter hub are by a model no hub uses now.
    await _upgraded(client, "bge-m3")

    started = await _start_the_worker(client)

    assert len(started) == 2
    # A hub indexed by its own embedding model, and a hub with no passages, are not under maintenance.
    assert await _overview(tea) == {
        "Coffee": (None, None),
        "Empty": (None, None),
        "Starter Hub": ({"done": 0, "left": 1}, {"rebuilt": 0, "left": 1}),
        "Tea": ({"done": 0, "left": 1}, {"rebuilt": 0, "left": 1}),
    }
    assert await _refusal_of_a_new_chat_session(tea) == (403, "Hub is under maintenance")

    await run_the_worker(client)
    events = await ask(client, tea, "How hot is oolong steeped?")

    assert set((await _overview(tea)).values()) == {(None, None)}
    assert [e["type"] for e in events] == ["token", "sources", "done"]
    assert "Oolong is steeped at 90 degrees" in client.providers.local.answering.received[0]
    assert "Espresso is pressed at 9 bar" not in client.providers.local.embedding.received


async def test_starting_again_writes_no_second_rebuild_work_during_the_rebuild_or_after_it(client):
    tea = await _hub(client)
    await tea.create("Oolong is steeped at 90 degrees")
    await tea.create("Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    await _upgraded(client, "bge-m3")
    assert len(await _start_the_worker(client)) == 2

    await client.worker.step()
    started_during = await _start_the_worker(client)
    await run_the_worker(client)
    started_after = await _start_the_worker(client)
    await run_the_worker(client)

    assert (started_during, started_after) == ([], [])
    # Each version was rebuilt once: no passage was embedded twice.
    rebuilt = client.providers.local.embedding.received
    assert {"Oolong is steeped at 90 degrees", "Sencha is steeped at 70 degrees"} <= set(rebuilt)
    assert len(rebuilt) == len(set(rebuilt))
