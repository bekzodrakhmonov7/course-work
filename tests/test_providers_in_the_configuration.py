"""The installation's providers are read from one configuration file, and the wiki refuses to start on one it cannot
trust (FR-17, SR-08, SR-10).

The wiki is started as `create_app` starts it, over a configuration file the test writes.
"""

import logging
from pathlib import Path

import pytest

from course_work.config import get_settings
from course_work.main import create_app
from course_work.services.ai.factory import Use, build_client
from course_work.services.ai.providers import ProvidersRefused

LOCAL = """
[[providers]]
name = "local"
kind = "ollama"
address = "http://127.0.0.1:11434"
location = "on_premises"
models = [
    { name = "qwen3:4b", purpose = "answering", default = true },
    { name = "bge-m3", purpose = "embedding", dimensions = 1024, default = true },
]
"""

CLOUD = """
[[providers]]
name = "openai"
kind = "openai"
address = "https://api.openai.com/v1"
location = "cloud"
agreement = "DPA-2026-001"
key_file = "{key_file}"
models = [{{ name = "gpt-4o-mini", purpose = "answering" }}]
"""


@pytest.fixture
def configured(monkeypatch, tmp_path):
    """Starts the wiki over the providers written to a configuration file; the settings are read afresh around it."""

    def start(providers: str):
        path = tmp_path / "providers.toml"
        path.write_text(providers, encoding="utf-8")
        monkeypatch.setenv("WIKI_PROVIDERS_FILE", str(path))
        get_settings.cache_clear()
        return create_app()

    yield start
    monkeypatch.undo()
    get_settings.cache_clear()


def a_key_file(tmp_path, key: str = "sk-the-secret-key") -> str:
    path = tmp_path / "openai.key"
    path.write_text(key, encoding="utf-8")
    return path.as_posix()


def test_the_wiki_starts_with_the_example_configuration(configured):
    example = Path(__file__).parents[1] / "providers.example.toml"

    assert configured(example.read_text(encoding="utf-8")) is not None


@pytest.mark.parametrize(
    "providers, refusal",
    [
        (
            LOCAL + CLOUD.format(key_file="missing/openai.key"),
            'Provider "openai": its key file',
        ),
        (
            LOCAL + CLOUD.replace('agreement = "DPA-2026-001"', "").format(key_file=""),
            'Provider "openai": a cloud provider needs the reference of its data-processing agreement',
        ),
        (
            LOCAL.replace(", default = true }", " }", 1),
            "No on-premises default answering model",
        ),
        (
            LOCAL.replace("dimensions = 1024, default = true", "default = true"),
            'Provider "local": its embedding model "bge-m3" has no dimensions',
        ),
        (
            LOCAL.replace('purpose = "answering", ', ""),
            'Provider "local": its model "qwen3:4b" has no purpose',
        ),
        (
            LOCAL.replace('location = "on_premises"', 'location = "cloud"\nagreement = "DPA-1"'),
            "No on-premises default answering model",
        ),
        (
            LOCAL.replace("dimensions = 1024", "dimensions = 4097"),
            'Provider "local": its embedding model "bge-m3" has 4097 dimensions, more than the 4096 the search index '
            "stores",
        ),
        (
            LOCAL.replace('address = "http://127.0.0.1:11434"\n', ""),
            'Provider "local": an on-premises provider needs its address',
        ),
        (
            LOCAL.replace('dimensions = 1024,', 'dimensions = 1024, closeness_limit = "0.4",'),
            'Provider "local": the closeness limit of its model "bge-m3" is not a cosine distance',
        ),
        (
            LOCAL.replace(
                "default = true },\n]",
                'default = true },\n    { name = "nomic-embed-text", purpose = "embedding", dimensions = 768 },\n]',
            ),
            'Provider "local": its embedding model "nomic-embed-text" is a second on-premises embedding model',
        ),
        (
            LOCAL + LOCAL.replace('name = "local"', 'name = "local-too"').replace(", default = true", ""),
            'Provider "local-too": its embedding model "bge-m3" is a second on-premises embedding model',
        ),
    ],
    ids=[
        "key file missing",
        "no agreement",
        "no default",
        "no dimensions",
        "no purpose",
        "default in the cloud",
        "too many dimensions",
        "on premises without an address",
        "closeness limit no distance",
        "second on-premises embedding model",
        "second on-premises embedding model of another provider",
    ],
)
def test_the_wiki_refuses_to_start_naming_the_provider_and_the_reason(configured, providers, refusal):
    with pytest.raises(ProvidersRefused) as refused:
        configured(providers)

    assert refusal in str(refused.value)


@pytest.mark.parametrize("variable", ["LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"])
def test_the_wiki_refuses_to_start_while_request_tracing_to_an_outside_service_is_switched_on(
    configured, monkeypatch, variable
):
    monkeypatch.setenv(variable, "true")

    with pytest.raises(ProvidersRefused, match=f"Request tracing to an outside service is switched on \\({variable}\\)"):
        configured(LOCAL)


def test_the_wiki_keeps_the_path_of_a_key_file_never_the_key(configured, tmp_path):
    app = configured(LOCAL + CLOUD.format(key_file=a_key_file(tmp_path, "sk-the-secret-key")))

    providers = app.state.model_giver.providers
    assert "openai.key" in repr(providers)
    assert "sk-the-secret-key" not in repr(providers)


def test_a_client_built_with_a_key_shows_it_nowhere_and_logs_it_nowhere(configured, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    app = configured(LOCAL + CLOUD.format(key_file=a_key_file(tmp_path, "sk-the-secret-key")))
    [cloud] = [p for p in app.state.model_giver.providers if p.location == "cloud"]

    client = build_client(cloud, "gpt-4o-mini", Use.answering)

    assert "sk-the-secret-key" not in repr(client) + str(client)
    assert "sk-the-secret-key" not in caplog.text
