
from tests.api import run_the_worker, security_events
from tests.hubs import HubOverHttp, hub_with_editor

CLOUD_ANSWERING = {"provider": "cloud", "name": "cloud-answering"}


async def models_of(hub: HubOverHttp, headers: dict | None = None):
    return await hub.client.get(f"/hubs/{hub.id}/models", headers=headers or hub.admin)


async def change_models(hub: HubOverHttp, headers: dict | None = None, **change):
    return await hub.client.patch(f"/hubs/{hub.id}/models", headers=headers or hub.admin, json=change)


CLOUD_EMBEDDING = {"provider": "cloud", "name": "cloud-embedding"}


async def model_change_records(client) -> list[dict]:
    """The security events of model changes, oldest first, each as its fields: by the system where no one acted."""
    return [
        {
            "hub_id": event["object_id"],
            **{name: event["details"][name] for name in ("setting", "before", "after")},
            "by": "system" if event["details"].get("by_system") else event["actor"]["email"],
        }
        for event in reversed(await security_events(client, type="hub_model_changed"))
    ]


UNAVAILABLE = "The hub's search is unavailable: a system administrator can restore it"


async def tea_indexed_by_the_cloud(client):
    """"Tea", indexed by the cloud, with a page indexed and a chat session its viewer started: `hub.session_id`."""
    hub = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    hub.page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    assert started.status_code == 201, started.text
    hub.session_id = started.json()["id"]
    return hub


async def switch_cloud_provider(hub, how: str) -> None:
    switched = await hub.client.post(f"/admin/providers/cloud/switch-{how}", headers=hub.admin)
    assert switched.status_code == 200, switched.text


async def refusals_of_a_viewer(hub) -> tuple:
    """What the hub's viewer is answered for a new chat session and for a question in the one started earlier."""
    client = hub.client
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    asked = await client.post(f"/chat/sessions/{hub.session_id}/messages", headers=hub.viewer, json={"content": "?"})
    return (started.status_code, started.json()["detail"]), (asked.status_code, asked.json()["detail"])


LOCAL_LABEL = {"provider": "local", "name": "local-answering", "location": "on_premises"}


LOCAL_ANSWERING = {"provider": "local", "name": "local-answering"}
LOCAL_EMBEDDING = {"provider": "local", "name": "fake-embedding"}
