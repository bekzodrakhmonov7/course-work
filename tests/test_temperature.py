"""The answering model runs at temperature 0 whatever its provider, the content scan's too, so the same question
over the same sources is answered the same way. A model registered in providers.toml with `takes_no_temperature =
true` refuses a request that names one; then it is given none, answering or scanning. The wiki does not guess it from
the model's name."""

import pytest

from course_work.services.ai.factory import Use, build_client
from course_work.services.ai.providers import load_providers
from tests.fakes import TEI_PROVIDERS

KINDS = ["openai", "anthropic", "google", "ollama"]


@pytest.fixture
def registered(tmp_path):
    """The provider of `kind` registered with its answering model "o3-mini", as providers.toml registers it, beside
    the on-premises defaults; `takes_no_temperature` is written on the model when given."""

    def register(kind: str, takes_no_temperature: str | None = None):
        (tmp_path / "the.key").write_text("sk-test", encoding="utf-8")
        flag = "" if takes_no_temperature is None else f", takes_no_temperature = {takes_no_temperature}"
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
agreement = "DPA-2026-001"
key_file = "the.key"
models = [{{ name = "o3-mini", purpose = "answering"{flag} }}]
"""
            + TEI_PROVIDERS,
            encoding="utf-8",
        )
        [provider] = [p for p in load_providers(path) if p.name == kind]
        return provider

    return register


@pytest.mark.parametrize("kind", KINDS)
def test_the_answering_model_runs_at_temperature_0_whatever_its_provider(registered, kind):
    assert build_client(registered(kind), "o3-mini", Use.answering).temperature == 0


# shortcut: langchain_google_genai cannot leave the temperature out (its own default, 0.7, or 1.0 for Gemini 3, is
# sent); Gemini takes one, so no installation registers a Gemini model as refusing it. Test it here if the library ever
# allows None.
@pytest.mark.parametrize("kind", ["openai", "anthropic", "ollama"])
def test_a_model_registered_as_taking_no_temperature_is_given_none(registered, kind):
    provider = registered(kind, takes_no_temperature="true")

    assert build_client(provider, "o3-mini", Use.answering).temperature is None


@pytest.mark.parametrize("flag", [None, "false"])
def test_a_model_not_registered_as_taking_no_temperature_is_given_0(registered, flag):
    provider = registered("openai", takes_no_temperature=flag)

    assert build_client(provider, "o3-mini", Use.answering).temperature == 0


def test_an_openai_compatible_answering_model_is_asked_to_report_its_tokens_as_it_streams(registered):
    # Without it the provider reports no tokens in a streamed answer, and the question record would keep none.
    assert build_client(registered("openai"), "o3-mini", Use.answering).stream_usage is True
