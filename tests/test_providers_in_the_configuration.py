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

OLLAMA = """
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

# The reranking model and the checking model, each at a TEI service of its own.
RERANKING_PROVIDER = """
[[providers]]
name = "reranking"
kind = "tei"
address = "http://127.0.0.1:8081"
location = "on_premises"
models = [{ name = "BAAI/bge-reranker-v2-m3", purpose = "reranking", default = true, limit = 0.25 }]
"""

CHECKING_PROVIDER = """
[[providers]]
name = "checking"
kind = "tei"
address = "http://127.0.0.1:8082"
location = "on_premises"
models = [{ name = "mdeberta-nli", purpose = "verification", default = true, limit = 0.75 }]
"""

TEI = RERANKING_PROVIDER + CHECKING_PROVIDER
LOCAL = OLLAMA + TEI

CLOUD = """
[[providers]]
name = "openai"
kind = "openai"
address = "https://api.openai.com/v1"
location = "cloud"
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
            LOCAL + CLOUD.replace('location = "cloud"', 'location = "cloud"\nagreement = "DPA-1"').format(key_file=""),
            'Provider "openai": "agreement" is not a setting of a provider',
        ),
        (
            LOCAL
            + CLOUD.replace('location = "cloud"', 'location = "cloud"\ntransfer_mechanism = "SCC"').format(key_file=""),
            'Provider "openai": "transfer_mechanism" is not a setting of a provider',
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
            OLLAMA.replace('location = "on_premises"', 'location = "cloud"') + TEI,
            "No on-premises default answering model",
        ),
        (
            LOCAL.replace("dimensions = 1024", "dimensions = 1025"),
            'Provider "local": its embedding model "bge-m3" has 1025 dimensions, more than the 1024 the search index '
            "stores",
        ),
        (
            LOCAL.replace('address = "http://127.0.0.1:11434"\n', ""),
            'Provider "local": an on-premises provider needs its address',
        ),
        (
            LOCAL.replace('dimensions = 1024,', 'dimensions = 1024, closeness_limit = 0.4,'),
            'Provider "local": its model "bge-m3" names a closeness limit, which the relevance limit replaces: '
            "remove closeness_limit and give the reranking model its limit",
        ),
        (
            LOCAL.replace(
                "default = true },\n]",
                'default = true },\n    { name = "nomic-embed-text", purpose = "embedding", dimensions = 768 },\n]',
            ),
            'Provider "local": its embedding model "nomic-embed-text" is a second on-premises embedding model',
        ),
        (
            LOCAL + OLLAMA.replace('name = "local"', 'name = "local-too"').replace(", default = true", ""),
            'Provider "local-too": its embedding model "bge-m3" is a second on-premises embedding model',
        ),
    ],
    ids=[
        "key file missing",
        "agreement named",
        "transfer mechanism named",
        "no default",
        "no dimensions",
        "no purpose",
        "default in the cloud",
        "too many dimensions",
        "on premises without an address",
        "closeness limit named",
        "second on-premises embedding model",
        "second on-premises embedding model of another provider",
    ],
)
def test_the_wiki_refuses_to_start_naming_the_provider_and_the_reason(configured, providers, refusal):
    with pytest.raises(ProvidersRefused) as refused:
        configured(providers)

    assert refusal in str(refused.value)


RERANKING = 'models = [{ name = "BAAI/bge-reranker-v2-m3", purpose = "reranking", default = true, limit = 0.25 }]'
CHECKING = 'models = [{ name = "mdeberta-nli", purpose = "verification", default = true, limit = 0.75 }]'


@pytest.mark.parametrize(
    "providers, refusal",
    [
        (
            OLLAMA + TEI.replace(RERANKING, "models = []"),
            "The installation has exactly one reranking model, at an on-premises provider, marked default = true, "
            "with its limit; none is registered",
        ),
        (
            LOCAL + CHECKING_PROVIDER.replace('name = "checking"', 'name = "checking-too"'),
            "The installation has exactly one verification model, at an on-premises provider, marked default = true, "
            "with its limit; 2 are registered",
        ),
        (
            OLLAMA + TEI.replace(CHECKING, CHECKING.replace(" default = true,", "")),
            'Provider "checking": its verification model "mdeberta-nli" is not marked default = true',
        ),
        (
            OLLAMA + TEI.replace(CHECKING, CHECKING.replace(", limit = 0.75", "")),
            'Provider "checking": its verification model "mdeberta-nli" has no limit, a number from 0 to 1',
        ),
        (
            OLLAMA + TEI.replace(RERANKING, RERANKING.replace("0.25", "1.5")),
            'Provider "reranking": its reranking model "BAAI/bge-reranker-v2-m3" has no limit, a number from 0 to 1',
        ),
        (
            OLLAMA + TEI.replace(RERANKING, RERANKING.replace("0.25", '"0.25"')),
            'Provider "reranking": its reranking model "BAAI/bge-reranker-v2-m3" has no limit, a number from 0 to 1',
        ),
        (
            OLLAMA
            + TEI.replace(
                'name = "reranking"\nkind = "tei"\naddress = "http://127.0.0.1:8081"\nlocation = "on_premises"',
                'name = "reranking"\nkind = "tei"\naddress = "https://rerank.example.test"\nlocation = "cloud"',
            ),
            'Provider "reranking": its reranking model "BAAI/bge-reranker-v2-m3" is at a cloud provider; it must be '
            "on premises",
        ),
        (
            OLLAMA + TEI.replace(CHECKING, 'models = [{ name = "qwen3:4b", purpose = "answering" }]'),
            'Provider "checking": a provider of kind tei serves reranking and verification models only, not its '
            'answering model "qwen3:4b"',
        ),
        (
            OLLAMA.replace("default = true },\n]", f"default = true }},\n    {CHECKING[10:-1]},\n]")
            + TEI.replace(CHECKING, "models = []"),
            'Provider "local": its verification model "mdeberta-nli" needs a provider of kind tei',
        ),
    ],
    ids=[
        "no reranking model",
        "two checking models",
        "checking model not default",
        "checking model without its limit",
        "limit above 1",
        "limit no number",
        "reranking model in the cloud",
        "answering model at tei",
        "checking model at ollama",
    ],
)
def test_the_wiki_refuses_to_start_unless_it_has_one_on_premises_reranking_and_checking_model_with_its_limit(
    configured, providers, refusal
):
    with pytest.raises(ProvidersRefused) as refused:
        configured(providers)

    assert refusal in str(refused.value)


def test_the_wiki_starts_with_a_cloud_provider_that_names_no_agreement(configured):
    providers = configured(LOCAL + CLOUD.format(key_file="")).state.model_giver.providers

    assert [p.name for p in providers if p.location == "cloud"] == ["openai"]


def test_the_wiki_gives_the_reranking_and_checking_models_of_the_installation_with_their_limits(configured):
    model_giver = configured(LOCAL + CLOUD.format(key_file="")).state.model_giver

    reranking, checking = model_giver.reranking_model(), model_giver.checking_model()

    assert (reranking.provider, reranking.name, reranking.limit) == ("reranking", "BAAI/bge-reranker-v2-m3", 0.25)
    assert (checking.provider, checking.name, checking.limit) == ("checking", "mdeberta-nli", 0.75)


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
