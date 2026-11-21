"""A system administrator switches a cloud provider off and on (FR-17, docs/adr/0014).

Whether a provider is switched off is kept in the database; no row means switched on. A model is permitted in a hub
only while its provider is switched on, and the module that gives a model reads that at every call. Switching a
provider off gives the hubs that answer, scan or are indexed by it the installation's defaults, the last putting them
under maintenance; switching it on changes no hub. The fake registry of tests/providers.toml has an on-premises
provider "local" and a cloud provider "cloud", whose fakes record every text they are given.
"""

import logging

import pytest
from sqlalchemy import delete

from course_work.models import Hub, ModelPolicy, SwitchedOffProvider
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelRefused
from tests.api import run_the_worker
from tests.fakes import FakeProviders
from tests.hubs import create_hub
from tests.test_a_hubs_model_policy import _change, _models
from tests.test_every_model_is_asked_of_one_module import ask
from tests.test_index_status import Hub as HubOverHttp, _hub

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
            scan_provider="cloud",
            scan_model="cloud-answering",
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
        session.add(SwitchedOffProvider(provider="cloud"))
        await session.commit()

    with pytest.raises(ModelRefused, match="switched off"):
        await providers.model_giver.model(hub.id, use)

    async with sessions() as session:
        await session.execute(delete(SwitchedOffProvider))
        await session.commit()
    assert (await providers.model_giver.model(hub.id, use)).provider == "cloud"


# ---------- the system administrator's routes, over HTTP ----------

LOCAL_ANSWERING = {"provider": "local", "name": "local-answering"}
CLOUD_ANSWERING = {"provider": "cloud", "name": "cloud-answering"}
LOCAL_EMBEDDING = {"provider": "local", "name": "fake-embedding"}
CLOUD_EMBEDDING = {"provider": "cloud", "name": "cloud-embedding"}


async def _hubs_of_the_cloud(client) -> tuple[HubOverHttp, HubOverHttp]:
    """"Tea" answers by the cloud, its scan following, and is indexed by it, a page of it indexed; "Coffee" answers
    on-premises and scans by the cloud."""
    tea = await _hub(client)
    token = tea.admin["Authorization"].removeprefix("Bearer ")
    coffee = HubOverHttp(client, (await create_hub(client, token, "Coffee"))["id"], tea.admin, tea.editor, tea.viewer)
    for hub, change in [
        (tea, {"answering_model": CLOUD_ANSWERING, "embedding_model": CLOUD_EMBEDDING}),
        (coffee, {"scan_model": CLOUD_ANSWERING}),
    ]:
        changed = await _change(hub, policy="any_configured_provider", **change)
        assert changed.status_code == 200, changed.text
    tea.page_id = await tea.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    return tea, coffee


async def _providers(client, headers) -> dict[str, dict]:
    listed = await client.get("/admin/providers", headers=headers)
    assert listed.status_code == 200, listed.text
    return {provider["name"]: provider for provider in listed.json()}


async def test_the_list_of_providers_shows_their_models_whether_switched_on_and_hubs_in_counts_only(client):
    tea, _ = await _hubs_of_the_cloud(client)

    listed = await client.get("/admin/providers", headers=tea.admin)

    assert listed.status_code == 200, listed.text
    assert listed.json() == [
        {
            "name": "local",
            "location": "on_premises",
            "models": [
                {"name": "local-answering", "purpose": "answering"},
                {"name": "fake-embedding", "purpose": "embedding"},
            ],
            "switched_on": True,
            # "Starter Hub", "Coffee"; "Starter Hub", "Tea" scanning by the answering model; "Starter Hub", "Coffee".
            "hubs": {"answering": 2, "scan": 1, "embedding": 2},
        },
        {
            "name": "cloud",
            "location": "cloud",
            "models": [
                {"name": "cloud-answering", "purpose": "answering"},
                {"name": "cloud-embedding", "purpose": "embedding"},
            ],
            "switched_on": True,
            "hubs": {"answering": 1, "scan": 2, "embedding": 1},
        },
    ]
    for hidden in ("Tea", "Coffee", "Starter Hub", "Oolong", "key", "127.0.0.1", "example.test"):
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
    """The models a hub's settings say it uses, the scan's being the answering model's when it names none."""
    answering = {key: models["answering_model"][key] for key in ("provider", "name")}
    return {
        "answering": answering,
        "scan": models["scan_model"] or answering,
        "embedding": models["embedding_model"],
    }


async def test_switching_a_cloud_provider_off_gives_its_hubs_the_defaults_counted_before_and_sends_it_nothing_more(
    client,
):
    tea, coffee = await _hubs_of_the_cloud(client)
    before = {hub.id: _in_use((await _models(hub)).json()) for hub in (tea, coffee)}
    sent = list(client.providers.cloud.received)

    shown = await client.get("/admin/providers/cloud/switching-off", headers=tea.admin)
    switched = await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)

    assert shown.status_code == 200, shown.text
    assert switched.status_code == 200, switched.text
    assert (switched.json()["switched_on"], switched.json()["hubs"]) == (False, {"answering": 0, "scan": 0, "embedding": 0})
    after = {hub.id: (await _models(hub)).json() for hub in (tea, coffee)}
    changed = {use: sum(before[h][use] != _in_use(after[h])[use] for h in before) for use in shown.json()}
    assert shown.json() == changed == {"answering": 1, "scan": 2, "embedding": 1}
    for models in after.values():
        assert _in_use(models) == {"answering": LOCAL_ANSWERING, "scan": LOCAL_ANSWERING, "embedding": LOCAL_EMBEDDING}
    assert after[tea.id]["maintenance"] == {"rebuilt": 0, "left": 1}
    assert after[coffee.id]["maintenance"] is None
    asked = await client.post("/chat/sessions", headers=tea.viewer, json={"hub_id": tea.id})
    assert (asked.status_code, asked.json()["detail"]) == (403, "Hub is under maintenance")

    await tea.save(tea.page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    events = await ask(client, tea, "Sencha?")

    assert [e["type"] for e in events] == ["token", "sources", "done"]
    assert client.providers.local.answering.received[-1] == "Sencha?"
    assert "Sencha is steeped at 70 degrees" in client.providers.local.scan.asked
    assert client.providers.cloud.received == sent


async def test_a_hub_whose_model_was_replaced_says_so_in_its_settings_until_its_hub_administrator_changes_them(client):
    tea, coffee = await _hubs_of_the_cloud(client)

    await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)

    assert (await _models(tea)).json()["replaced_models"] == [
        {"use": "answering", **CLOUD_ANSWERING},
        {"use": "embedding", **CLOUD_EMBEDDING},
    ]
    assert (await _models(coffee)).json()["replaced_models"] == [{"use": "scan", **CLOUD_ANSWERING}]
    changed = await _change(tea, scan_model=None)
    assert (changed.json()["replaced_models"], (await _models(tea)).json()["replaced_models"]) == ([], [])
    assert (await _models(coffee)).json()["replaced_models"] == [{"use": "scan", **CLOUD_ANSWERING}]


async def test_a_hub_administrator_cannot_choose_a_model_of_a_switched_off_provider_and_may_again_once_it_is_on(client):
    tea, _ = await _hubs_of_the_cloud(client)
    await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)

    read = await _models(tea)
    refused = await _change(tea, answering_model=CLOUD_ANSWERING)

    assert {(m["provider"], m["name"]) for m in read.json()["models"]} == {
        ("local", "local-answering"),
        ("local", "fake-embedding"),
    }
    assert (refused.status_code, refused.json()["detail"]) == (
        400,
        '"cloud-answering" of provider "cloud" is not permitted: its provider is switched off',
    )

    switched = await client.post("/admin/providers/cloud/switch-on", headers=tea.admin)

    assert switched.status_code == 200, switched.text
    assert switched.json()["switched_on"] is True
    assert (await _models(tea)).json() == {
        **read.json(),
        "models": [
            *read.json()["models"],
            {**CLOUD_ANSWERING, "purpose": "answering", "location": "cloud"},
            {**CLOUD_EMBEDDING, "purpose": "embedding", "location": "cloud"},
        ],
    }
    chosen = await _change(tea, answering_model=CLOUD_ANSWERING)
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
    assert (await _models(tea)).json()["replaced_models"] == []


async def test_each_switch_is_written_as_a_security_event_with_who_and_when(client, caplog):
    tea, _ = await _hubs_of_the_cloud(client)
    caplog.set_level(logging.WARNING)

    await client.post("/admin/providers/cloud/switch-off", headers=tea.admin)
    off_at = client.clock.now.isoformat()
    client.clock.pass_(hours=1)
    await client.post("/admin/providers/cloud/switch-on", headers=tea.admin)
    on_at = client.clock.now.isoformat()

    assert [r.getMessage() for r in caplog.records if r.getMessage().startswith("Provider")] == [
        f"Provider 'cloud' switched off by 'admin@example.com' at {off_at}",
        f"Provider 'cloud' switched on by 'admin@example.com' at {on_at}",
    ]
