"""Each answer names the model that wrote it and whether the question left the organisation: the model label (FR-19).

The label is kept with the answer when it is written, so it stays that of the model that wrote it after the hub's
answering model is changed or its provider switched off. The fake registry of tests/providers.toml has an on-premises
provider "local" and a cloud provider "cloud".
"""

from sqlalchemy import update

from course_work.models import Hub as HubRow
from tests.api import run_the_worker
from tests.chat import sse_events
from tests.hubs import HubOverHttp, hub_with_editor
from tests.test_a_hubs_model_policy import CLOUD_ANSWERING, CLOUD_EMBEDDING, _change

LOCAL_LABEL = {"provider": "local", "name": "local-answering", "location": "on_premises"}
CLOUD_LABEL = {"provider": "cloud", "name": "cloud-answering", "location": "cloud"}


async def _ask(hub: HubOverHttp, question: str) -> tuple[str, dict]:
    """The viewer asks in a new chat session; its id and the answer's `done` event."""
    started = await hub.client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    assert started.status_code == 201, started.text
    answered = await hub.client.post(
        f"/chat/sessions/{started.json()['id']}/messages", headers=hub.viewer, json={"content": question}
    )
    assert answered.status_code == 200, answered.text
    return started.json()["id"], sse_events(answered.text)[-1]


async def _answer(hub: HubOverHttp, session_id: str) -> dict:
    read = await hub.client.get(f"/chat/sessions/{session_id}", headers=hub.viewer)
    assert read.status_code == 200, read.text
    [question, answer] = read.json()["messages"]
    assert (question["model"], answer["role"]) == (None, "assistant")
    return answer


async def test_answers_before_and_after_a_change_of_model_keep_the_labels_of_the_models_that_wrote_them(client):
    hub = await hub_with_editor(client, policy="any_configured_provider")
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


async def test_a_not_found_sentence_no_model_was_asked_for_names_no_model_but_where_the_question_went(client):
    hub = await hub_with_editor(client)

    session_id, done = await _ask(hub, "Anything?")

    expected = {"provider": None, "name": None, "location": "on_premises"}
    assert (done["type"], done["model"]) == ("done", expected)
    assert (await _answer(hub, session_id))["model"] == expected


async def test_a_question_searched_by_a_cloud_embedding_model_was_sent_to_the_cloud_whatever_model_answered(client):
    hub = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    empty, done_empty = await _ask(hub, "Anything?")
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)

    answered, done_answered = await _ask(hub, "Oolong?")

    not_found = {"provider": None, "name": None, "location": "cloud"}
    local_answering_sent_to_cloud = {**LOCAL_LABEL, "location": "cloud"}
    assert done_empty["model"] == not_found
    assert done_answered["model"] == local_answering_sent_to_cloud
    assert (await _answer(hub, empty))["model"] == not_found
    assert (await _answer(hub, answered))["model"] == local_answering_sent_to_cloud


async def _fails() -> None:
    raise ConnectionError("the answering model went away")


async def test_an_answer_that_fails_part_way_names_its_model_and_where_the_question_went(client):
    hub = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    client.providers.local.answering.answer = ["Half an", _fails]

    _, error = await _ask(hub, "Oolong?")

    assert (error["type"], error["model"]) == ("error", {**LOCAL_LABEL, "location": "cloud"})


async def test_an_answering_model_that_fails_before_its_first_word_still_names_the_model_asked(client):
    hub = await hub_with_editor(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    client.providers.local.answering.fail = True

    _, error = await _ask(hub, "Oolong?")

    assert (error["type"], error["model"]) == ("error", LOCAL_LABEL)


async def test_a_question_whose_answering_model_is_not_given_names_no_model_but_where_the_question_went(client):
    hub = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    # A model the hub chose and the configuration no longer registers.
    async with client.sessions() as session:
        await session.execute(
            update(HubRow).where(HubRow.id == hub.id).values(answering_provider="local", answering_model="gone")
        )
        await session.commit()

    _, error = await _ask(hub, "Oolong?")

    assert (error["type"], error["model"]) == ("error", {"provider": None, "name": None, "location": "cloud"})


async def test_a_question_a_cloud_embedding_model_failed_to_search_still_says_it_was_sent_to_the_cloud(client):
    hub = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    client.providers.cloud.embedding.fail = True

    _, error = await _ask(hub, "Oolong?")

    assert (error["type"], error["model"]) == ("error", {"provider": None, "name": None, "location": "cloud"})
