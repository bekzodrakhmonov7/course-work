"""The answer as it is sent to the asker (FR-12): a stream no proxy holds back, and a hub whose answering model is not
given says so rather than blaming the provider.

The wiki over HTTP has the fake registry of tests/providers.toml, an on-premises provider "local" and a cloud provider
"cloud", whose fakes record every text they are given.
"""

from sqlalchemy import update

from course_work.models import Hub as HubRow
from tests.api import run_the_worker
from tests.hubs import hub_with_editor
from tests.test_every_model_is_asked_of_one_module import ask
from tests.test_question_records import records


async def test_the_answer_stream_is_sent_uncached_and_unbuffered(client):
    hub = await hub_with_editor(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})

    answered = await client.post(
        f"/chat/sessions/{started.json()['id']}/messages", headers=hub.viewer, json={"content": "oolong"}
    )

    assert answered.status_code == 200, answered.text
    assert answered.headers["content-type"].startswith("text/event-stream")
    assert answered.headers["cache-control"] == "no-cache"
    assert answered.headers["x-accel-buffering"] == "no"


async def test_a_hub_whose_answering_model_is_not_given_says_so_and_asks_no_model(client):
    hub = await hub_with_editor(client)
    await hub.create("oolong")
    await run_the_worker(client)
    # A model the hub chose and the configuration no longer registers.
    async with client.sessions() as session:
        await session.execute(
            update(HubRow).where(HubRow.id == hub.id).values(answering_provider="local", answering_model="gone")
        )
        await session.commit()
    asked_before = list(client.providers.local.answering.received)

    events = await ask(client, hub, "oolong")

    assert events == [
        {
            "type": "error",
            "content": "The hub's answering model is unavailable. Please tell a hub administrator.",
            "model": {"provider": None, "name": None, "location": "on_premises"},
        }
    ]
    assert client.providers.local.answering.received == asked_before
    assert client.providers.cloud.received == []
    [record] = await records(client)
    assert (record.end, record.model, record.answer) == ("failed", None, "")
    # No provider was asked, so none is recorded as having failed.
    read = await client.get("/admin/security-events", headers=hub.admin)
    assert read.status_code == 200, read.text
    assert [e for e in read.json()["events"] if e["type"] == "provider_error"] == []
