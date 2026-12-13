"""A system administrator switches a cloud provider off and on (FR-17, docs/adr/0014).

Whether a provider is switched off is kept in its row of the registry, in the database. A model is permitted in a hub
only while its provider is switched on, and the module that gives a model reads that at every call. Switching a
provider off gives the hubs that answer by it the installation's default answering model; a hub indexed by it keeps
its embedding model and is without it while the provider is off. Switching it on changes no hub. The fake registry of tests/providers.toml has an on-premises
provider "local" and a cloud provider "cloud", whose fakes record every text they are given.
"""


import pytest
from sqlalchemy import update

from course_work.models import Hub, ModelPolicy, RegisteredProvider
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelRefused
from course_work.services.search_index import EMBEDDING_BATCH, SCAN_BATCH
from tests.answers import ask_in_hub
from tests.api import run_the_worker, time_passes, token_of
from tests.fakes import FakeProviders
from tests.hubs import HubOverHttp, create_hub, hub_with_editor
from tests.models import (
    CLOUD_ANSWERING,
    CLOUD_EMBEDDING,
    LOCAL_ANSWERING,
    LOCAL_EMBEDDING,
    UNAVAILABLE,
    change_models,
    model_change_records,
    models_of,
    refusals_of_a_viewer,
    switch_cloud_provider,
    tea_indexed_by_the_cloud,
)

# ---------- the module ----------


async def _a_hub_of_the_cloud(sessions) -> Hub:
    async with sessions() as session:
        hub = Hub(
            name="Tea",
            model_policy=ModelPolicy.any_configured_provider,
            answering_provider="cloud",
            answering_model="cloud-answering",
            embedding_provider="cloud",
            embedding_model="cloud-embedding",
        )
        session.add(hub)
        await session.commit()
    return hub


@pytest.mark.parametrize("use", list(Use))
async def test_the_module_refuses_a_model_of_a_switched_off_provider_from_the_next_call_made_through_another_session(
    sessions, use
):
    providers = FakeProviders(sessions)
    hub = await _a_hub_of_the_cloud(sessions)
    assert (await providers.model_giver.model(hub.id, use)).provider == "cloud"

    async with sessions() as session:
        await session.execute(update(RegisteredProvider).where(RegisteredProvider.name == "cloud").values(switched_on=False))
        await session.commit()

    with pytest.raises(ModelRefused, match="switched off"):
        await providers.model_giver.model(hub.id, use)

    async with sessions() as session:
        await session.execute(update(RegisteredProvider).values(switched_on=True))
        await session.commit()
    assert (await providers.model_giver.model(hub.id, use)).provider == "cloud"


# ---------- the system administrator's routes, over HTTP ----------


async def _hubs_of_the_cloud(client) -> tuple[HubOverHttp, HubOverHttp]:
    """"Tea" answers by the cloud, and so scans by it, and is indexed by it, a page of it indexed; "Coffee" answers by
    the cloud and is indexed on-premises."""
    tea = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    token = token_of(tea.admin)
    created = await create_hub(client, token, "Coffee", policy="any_configured_provider")
    coffee = HubOverHttp(client, created["id"], tea.admin, tea.editor, tea.viewer)
    for hub in (tea, coffee):
        changed = await change_models(hub, answering_model=CLOUD_ANSWERING)
        assert changed.status_code == 200, changed.text
    tea.page_id = await tea.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    return tea, coffee


async def _providers(client, headers) -> dict[str, dict]:
    listed = await client.get("/admin/providers", headers=headers)
    assert listed.status_code == 200, listed.text
    return {provider["name"]: provider for provider in listed.json()}


def _model(name, purpose, *, dimensions=None, default=False, limit=None) -> dict:
    return {
        "name": name,
        "purpose": purpose,
        "dimensions": dimensions,
        "default": default,
        "limit": limit,
        "takes_no_temperature": False,
        "no_thinking": False,
    }


async def test_the_list_of_providers_shows_the_registry_whether_switched_on_and_hubs_in_counts_only(client):
    tea, _ = await _hubs_of_the_cloud(client)

    listed = await client.get("/admin/providers", headers=tea.admin)

    assert listed.status_code == 200, listed.text
    assert listed.json() == [
        {
            "name": "local",
            "kind": "ollama",
            "address": "http://127.0.0.1:11434",
            "location": "on_premises",
            "access_key_set": False,
            "models": [
                _model("local-answering", "answering", default=True),
                _model("fake-embedding", "embedding", dimensions=16, default=True),
            ],
            "switched_on": True,
            # "Starter Hub"; "Starter Hub", "Coffee".
            "hubs": {"answering": 1, "embedding": 2},
        },
        # The installation's reranking and checking models, which no hub chooses.
        {
            "name": "reranking",
            "kind": "tei",
            "address": "http://127.0.0.1:8081",
            "location": "on_premises",
            "access_key_set": False,
            "models": [_model("fake-reranking", "reranking", default=True, limit=0.5)],
            "switched_on": True,
            "hubs": {"answering": 0, "embedding": 0},
        },
        {
            "name": "checking",
            "kind": "tei",
            "address": "http://127.0.0.1:8082",
            "location": "on_premises",
            "access_key_set": False,
            "models": [_model("fake-checking", "verification", default=True, limit=0.5)],
            "switched_on": True,
            "hubs": {"answering": 0, "embedding": 0},
        },
        {
            "name": "cloud",
            "kind": "openai",
            "address": "https://cloud.example.test/v1",
            "location": "cloud",
            "access_key_set": False,
            "models": [_model("cloud-answering", "answering"), _model("cloud-embedding", "embedding", dimensions=16)],
            "switched_on": True,
            "hubs": {"answering": 2, "embedding": 1},
        },
    ]
    for hidden in ("Tea", "Coffee", "Starter Hub", "Oolong"):
        assert hidden not in listed.text


async def test_the_providers_and_their_switch_are_refused_to_everyone_but_system_administrators(client):
    tea, _ = await _hubs_of_the_cloud(client)
    answers = set()
    for method, url in [
        ("GET", "/admin/providers"),
        ("GET", "/admin/providers/cloud/switching-off"),
        ("POST", "/admin/providers/cloud/switch-off"),
        ("POST", "/admin/providers/cloud/switch-on"),
    ]:
        for headers in (tea.editor, tea.viewer):
            response = await client.request(method, url, headers=headers)
            answers.add((response.status_code, response.json()["detail"]))

    assert answers == {(403, "Administrator access required")}
    assert (await _providers(client, tea.admin))["cloud"]["switched_on"] is True


def _in_use(models: dict) -> dict[str, dict]:
    """The models a hub's settings say it uses."""
    return {
        "answering": {key: models["answering_model"][key] for key in ("provider", "name")},
        "embedding": models["embedding_model"],
    }


async def test_switching_a_cloud_provider_off_gives_its_answering_hubs_the_default_and_touches_no_embedding_model(
    client,
):
    tea, coffee = await _hubs_of_the_cloud(client)
    sent = list(client.providers.cloud.received)

    shown = await client.get("/admin/providers/cloud/switching-off", headers=tea.admin)
    switched = await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)

    assert shown.status_code == 200, shown.text
    assert shown.json() == {"answering": 2, "embedding": 1}
    assert switched.status_code == 200, switched.text
    assert (switched.json()["switched_on"], switched.json()["hubs"]) == (False, {"answering": 0, "embedding": 1})
    after = {hub.id: _in_use((await models_of(hub)).json()) for hub in (tea, coffee)}
    assert after == {
        tea.id: {"answering": LOCAL_ANSWERING, "embedding": CLOUD_EMBEDDING},
        coffee.id: {"answering": LOCAL_ANSWERING, "embedding": LOCAL_EMBEDDING},
    }
    asked = await client.post("/chat/sessions", headers=tea.viewer, json={"hub_id": tea.id})
    assert (asked.status_code, asked.json()["detail"]) == (
        403,
        "The hub's search is unavailable: a system administrator can restore it",
    )

    await tea.save(tea.page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)

    # It waits for its embedding model unscanned.
    assert "Sencha is steeped at 70 degrees" not in client.providers.local.scan.asked
    assert (await tea.page(tea.page_id, tea.viewer))["content"] == "Oolong is steeped at 90 degrees"
    assert client.providers.cloud.received == sent


async def test_a_hub_administrator_cannot_choose_a_model_of_a_switched_off_provider_and_may_again_once_it_is_on(client):
    tea, _ = await _hubs_of_the_cloud(client)
    await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)

    read = await models_of(tea)
    refused = await change_models(tea, answering_model=CLOUD_ANSWERING)

    assert {(m["provider"], m["name"]) for m in read.json()["models"]} == {("local", "local-answering")}
    assert (refused.status_code, refused.json()["detail"]) == (
        400,
        '"cloud-answering" of provider "cloud" is not permitted: its provider is switched off',
    )

    switched = await client.post("/admin/providers/cloud/switch-on", headers=tea.admin)

    assert switched.status_code == 200, switched.text
    assert switched.json()["switched_on"] is True
    assert (await models_of(tea)).json() == {
        **read.json(),
        "models": [
            *read.json()["models"],
            {**CLOUD_ANSWERING, "purpose": "answering", "location": "cloud"},
        ],
    }
    chosen = await change_models(tea, answering_model=CLOUD_ANSWERING)
    assert (chosen.status_code, chosen.json()["answering_model"]) == (
        200,
        {**CLOUD_ANSWERING, "installation_default": False},
    )


async def test_the_on_premises_provider_cannot_be_switched_off_and_an_unknown_one_is_not_found(client):
    tea, _ = await _hubs_of_the_cloud(client)

    refused = await client.post("/admin/providers/local/switch-off", headers=tea.admin)
    unknown = await client.post("/admin/providers/elsewhere/switch-off", headers=tea.admin)

    assert (refused.status_code, refused.json()["detail"]) == (400, "An on-premises provider cannot be switched off")
    assert (unknown.status_code, unknown.json()["detail"]) == (404, "Provider not found")
    assert (await _providers(client, tea.admin))["local"]["switched_on"] is True


async def test_each_switch_is_recorded_as_a_security_event_with_who_and_when(client):
    tea, _ = await _hubs_of_the_cloud(client)

    await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)
    await client.post("/admin/providers/cloud/switch-on", headers=tea.admin)

    read = await client.get("/admin/security-events", headers=tea.admin)
    assert read.status_code == 200, read.text
    events = [
        {key: event[key] for key in ("type", "object_id", "outcome", "details")} | {"by": event["actor"]["email"]}
        for event in read.json()["events"]
        if event["type"].startswith("provider_")
    ]
    assert events == [
        {"type": "provider_switched_on", "object_id": "cloud", "outcome": "success", "details": {}, "by": "admin@example.com"},
        {
            "type": "provider_switched_off",
            "object_id": "cloud",
            "outcome": "success",
            "details": {"hubs_given_the_default": 2},
            "by": "admin@example.com",
        },
    ]
    on, off = (event["occurred_at"] for event in read.json()["events"] if event["type"].startswith("provider_"))
    assert off < on


async def test_switching_off_gives_each_hub_that_answered_by_it_the_default_with_a_record_and_switching_on_none(
    client,
):
    tea, coffee = await _hubs_of_the_cloud(client)
    before = len(await model_change_records(client))

    await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)
    switched_off = (await model_change_records(client))[before:]
    await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)
    await client.post("/admin/providers/cloud/switch-on", headers=tea.admin)

    assert sorted(switched_off, key=lambda record: record["hub_id"]) == sorted(
        (
            {
                "hub_id": hub.id,
                "setting": "answering_model",
                "before": "cloud/cloud-answering",
                "after": "installation_default",
                "by": "admin@example.com",
            }
            for hub in (tea, coffee)
        ),
        key=lambda record: record["hub_id"],
    )
    assert len(await model_change_records(client)) == before + 2
    for hub in (tea, coffee):
        assert _in_use((await models_of(hub)).json())["answering"] == LOCAL_ANSWERING


# ---------- work already begun ----------


def _large_file(texts: list[str]) -> bytes:
    """A PDF whose passages are "%PDF-1.4" and `texts`, as the fake extractor reads it."""
    return b"%PDF-1.4\n|" + "|".join(texts).encode()


@pytest.mark.parametrize("batches", [1, 3])
async def test_switching_off_while_a_large_attachment_is_indexed_sends_no_further_batch_and_the_hub_recovers_unaided(
    client, batches
):
    hub = await tea_indexed_by_the_cloud(client)
    embedding = client.providers.cloud.embedding
    texts = [f"Darjeeling note {i}" for i in range(EMBEDDING_BATCH * (batches - 1) + EMBEDDING_BATCH // 2)]
    uploaded = await hub.upload(hub.page_id, "notes.pdf", _large_file(texts))
    before = len(embedding.received)

    async def switching_off():
        await switch_cloud_provider(hub, "off")
        await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")

    embedding.while_embedding = switching_off
    for _ in range(5):
        await run_the_worker(client)
        await time_passes(client, hours=2)

    # The batch in flight when the provider was switched off, and nothing after it.
    in_flight = ["%PDF-1.4", *texts][:EMBEDDING_BATCH]
    assert embedding.received[before:] == in_flight
    assert await refusals_of_a_viewer(hub) == ((403, UNAVAILABLE), (403, UNAVAILABLE))
    assert await hub.attachment_states(hub.page_id, uploaded["id"], hub.editor) == [(1, "queued")]
    assert (await hub.page(hub.page_id, hub.viewer))["content"] == "Oolong is steeped at 90 degrees"

    await switch_cloud_provider(hub, "on")
    await time_passes(client, hours=2)
    await run_the_worker(client)
    events = await ask_in_hub(client, hub, texts[-1])

    assert {"Sencha is steeped at 70 degrees", *texts} <= set(embedding.received[before + len(in_flight) :])
    assert [e["type"] for e in events] == ["sentence", "done"]
    assert texts[-1] in "\n".join(client.providers.local.answering.received)


async def test_switching_off_while_a_large_attachment_is_scanned_sends_no_further_batch_and_it_is_scanned_locally(
    client,
):
    hub = await hub_with_editor(client, policy="any_configured_provider")
    assert (await change_models(hub, answering_model=CLOUD_ANSWERING)).status_code == 200
    page_id = await hub.create("Assam is steeped at 95 degrees")
    await run_the_worker(client)
    scan = client.providers.cloud.scan
    texts = [f"Darjeeling note {i}" for i in range(SCAN_BATCH * 2)]
    uploaded = await hub.upload(page_id, "notes.pdf", _large_file(texts))
    before = len(scan.asked)

    async def switching_off():
        await switch_cloud_provider(hub, "off")

    scan.while_asked = switching_off
    for _ in range(5):
        await run_the_worker(client)
        await time_passes(client, hours=2)

    # The batch in flight when the provider was switched off, and nothing after it.
    sent = scan.asked[before:]
    assert len(sent) == SCAN_BATCH
    assert set(sent) <= {"%PDF-1.4", *texts}
    assert set(texts) <= set(client.providers.local.scan.asked)
    assert await hub.attachment_states(page_id, uploaded["id"], hub.editor) == [(1, "done")]
