"""Each answer names the model that wrote it and whether the question left the organisation: the model label (FR-19).

The label is kept with the answer when it is written, so it stays that of the model that wrote it after the hub's
answering model is changed or its provider switched off. The fake registry of tests/providers.toml has an on-premises
provider "local" and a cloud provider "cloud".
"""

from tests.api import run_the_worker
from tests.test_a_hubs_model_policy import CLOUD_ANSWERING, _change
from tests.test_chat import sse_events
from tests.test_index_status import Hub, _hub

LOCAL_LABEL = {"provider": "local", "name": "local-answering", "location": "on_premises"}
CLOUD_LABEL = {"provider": "cloud", "name": "cloud-answering", "location": "cloud"}


async def _ask(hub: Hub, question: str) -> tuple[str, dict]:
    """The viewer asks in a new chat session; its id and the answer's `done` event."""
    started = await hub.client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    assert started.status_code == 201, started.text
    answered = await hub.client.post(
        f"/chat/sessions/{started.json()['id']}/messages", headers=hub.viewer, json={"content": question}
    )
    assert answered.status_code == 200, answered.text
    return started.json()["id"], sse_events(answered.text)[-1]


async def _answer(hub: Hub, session_id: str) -> dict:
    read = await hub.client.get(f"/chat/sessions/{session_id}", headers=hub.viewer)
    assert read.status_code == 200, read.text
    [question, answer] = read.json()["messages"]
    assert (question["model"], answer["role"]) == (None, "assistant")
    return answer


async def test_answers_before_and_after_a_change_of_model_keep_the_labels_of_the_models_that_wrote_them(client):
    hub = await _hub(client, policy="any_configured_provider")
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)

    before, done_before = await _ask(hub, "Oolong?")
    await _change(hub, answering_model=CLOUD_ANSWERING)
    after, done_after = await _ask(hub, "Oolong again?")
    switched = await client.post("/admin/providers/cloud/switch-off", headers=hub.admin)
    assert switched.status_code == 200, switched.text

    assert (done_before["type"], done_before["model"]) == ("done", LOCAL_LABEL)
    assert (done_after["type"], done_after["model"]) == ("done", CLOUD_LABEL)
    assert (await _answer(hub, before))["model"] == LOCAL_LABEL
    assert (await _answer(hub, after))["model"] == CLOUD_LABEL


async def test_a_not_found_sentence_no_model_was_asked_for_carries_no_label(client):
    hub = await _hub(client)

    session_id, done = await _ask(hub, "Anything?")

    assert (done["type"], done["model"]) == ("done", None)
    assert (await _answer(hub, session_id))["model"] is None
