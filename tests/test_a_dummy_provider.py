"""A provider of kind "dummy" answers with a fixed text and gives fixed embeddings, sending nothing anywhere: registered
in the configuration like any other kind (NFR-09), it is the adapter Chapter 4 inspects."""

from course_work.deps import get_model_giver
from course_work.services.ai.dummy import ANSWER
from course_work.services.ai.factory import Use, build_client
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import load_providers
from tests.accounts import sessions_as
from tests.api import run_the_worker
from tests.fakes import PROVIDERS_FILE
from tests.test_every_model_is_asked_of_one_module import ask
from tests.test_index_status import _hub

DUMMY = """
[[providers]]
name = "dummy"
kind = "dummy"
address = "http://dummy.invalid"
location = "on_premises"
models = [
    { name = "dummy-answering", purpose = "answering" },
]
"""


async def test_a_question_in_a_hub_whose_answering_model_is_the_dummy_one_is_answered_with_its_fixed_text(
    client, tmp_path
):
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    # The installation restarted with the dummy provider registered beside the others; its models are not faked.
    configuration = tmp_path / "providers.toml"
    configuration.write_text(PROVIDERS_FILE.read_text(encoding="utf-8") + DUMMY, encoding="utf-8")
    def build(provider, model, use):
        if provider.kind == "dummy":
            return build_client(provider, model, use)
        return getattr(client.providers, provider.name).model(use)

    giver = ModelGiver(load_providers(configuration), sessions_as(client.sessions, "api"), build=build)
    client.app.dependency_overrides[get_model_giver] = lambda: giver

    changed = await client.patch(
        f"/hubs/{hub.id}/models",
        headers=hub.admin,
        json={"answering_model": {"provider": "dummy", "name": "dummy-answering"}},
    )
    events = await ask(client, hub, "Oolong is steeped at 90 degrees")

    assert changed.status_code == 200, changed.text
    assert "".join(e["content"] for e in events if e["type"] == "token") == ANSWER
    assert events[-1]["type"] == "done"
