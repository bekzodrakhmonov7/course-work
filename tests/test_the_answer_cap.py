"""An answer stops at the room the prompt leaves it: every answering model, on-premises or cloud, is asked for at most
`ANSWER_ROOM_TOKENS` tokens of answer, the room an Ollama model's context holds beside the prompt's limit. An answer
cut there is read as any answer is: its complete sentences are checked and shown, the unfinished last one is not, and
the question record and the asker's `done` event say it was cut. Through the clients each provider's request is built
with, and over the messages endpoint with fake answering models put in place through the providers registry."""

import pytest
from langchain_core.messages import HumanMessage

from course_work.services.ai.factory import ANSWER_ROOM_TOKENS, Use, build_client
from course_work.services.ai.providers import load_providers
from tests.fakes import TEI_PROVIDERS


@pytest.fixture
def registered(tmp_path):
    """The provider of `kind` registered with its answering model `model`, beside the on-premises provider "local";
    the provider named `name`, that of `kind` by default."""

    def register(kind: str, model: str = "o3-mini", name: str | None = None):
        (tmp_path / "the.key").write_text("sk-test", encoding="utf-8")
        path = tmp_path / "providers.toml"
        path.write_text(
            f"""
[[providers]]
name = "local"
kind = "ollama"
address = "http://127.0.0.1:11434"
location = "on_premises"
models = [
    {{ name = "local-answering", purpose = "answering", default = true }},
    {{ name = "bge-m3", purpose = "embedding", dimensions = 1024, default = true }},
]

[[providers]]
name = "{kind}"
kind = "{kind}"
location = "cloud"
key_file = "the.key"
models = [{{ name = "{model}", purpose = "answering" }}]
"""
            + TEI_PROVIDERS,
            encoding="utf-8",
        )
        [provider] = [p for p in load_providers(path) if p.name == (name or kind)]
        return provider

    return register


# What each provider's request names as the most tokens of answer, read from the request its client builds.
ASKED_FOR = {
    "openai": lambda client, m: client._get_request_payload(m)["max_completion_tokens"],
    "anthropic": lambda client, m: client._get_request_payload(m)["max_tokens"],
    "google": lambda client, m: client._prepare_request(m)["config"].max_output_tokens,
    "ollama": lambda client, m: client._chat_params(m)["options"]["num_predict"],
}


# Each a model its provider knows, whose own most tokens of answer is far more than the room: Anthropic's library
# otherwise asks for the model's own most, and for 4,096 of a model it does not know.
MODELS = {"openai": "gpt-4.1", "anthropic": "claude-sonnet-4-5-20250929", "google": "gemini-2.5-flash", "ollama": "qwen3:8b"}


@pytest.mark.parametrize("kind", list(ASKED_FOR))
def test_every_answering_model_is_asked_for_at_most_the_room_the_prompt_leaves(registered, kind):
    client = build_client(registered(kind, MODELS[kind]), MODELS[kind], Use.answering)

    assert ASKED_FOR[kind](client, [HumanMessage("When does the office open?")]) == ANSWER_ROOM_TOKENS


def test_the_room_an_ollama_model_holds_beside_the_prompt_is_the_cap_of_its_answer(registered):
    client = build_client(registered("ollama"), "o3-mini", Use.answering)

    assert (client.num_predict, client.num_ctx - client.num_predict) == (ANSWER_ROOM_TOKENS, 16_500)


def test_the_embedding_model_is_asked_for_no_cap(registered):
    # Ollama's embedding client refuses any argument it does not know, a cap among them.
    client = build_client(registered("ollama", name="local"), "bge-m3", Use.embedding)

    assert not hasattr(client, "num_predict")
