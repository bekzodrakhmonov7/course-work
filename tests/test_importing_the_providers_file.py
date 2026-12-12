"""The registry of providers lives in the database (FR-17, SR-08, SR-10, docs/adr/0027). On the first start with an
empty registry the api imports the providers file, refusing to start on one that breaks a rule, naming it; each access
key is stored encrypted with the data keys and never shown; each provider switched off before stays so. After that the
file is ignored, with a warning. With no registry and no file the wiki starts, and refuses questions saying no model
is registered.

The api is started as `create_app` starts it, over an empty registry and a providers file the test writes.
"""

import logging
import os
from pathlib import Path

import pytest
from sqlalchemy import delete, update

from course_work.config import get_settings
from course_work.data_keys import DataKeys
from course_work.main import create_app
from course_work.models import Hub, RegisteredProvider, SwitchedOffProvider
from course_work.re_encrypt import missing_keys, re_encrypt
from course_work.services.ai.factory import Use, build_client
from course_work.services.ai.model_giver import NO_MODEL_REGISTERED, ModelGiver
from course_work.services.ai.providers import ProvidersRefused
from course_work.services.storage import FileStorage
from tests.accounts import sessions_as
from tests.api import auth_header, signed_in_first_system_administrator
from tests.data_keys import key_line
from tests.hubs import hub_with_editor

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


async def empty_the_registry(client) -> None:
    """As a database the registry was never imported into."""
    async with client.sessions() as session:
        await session.execute(delete(RegisteredProvider))
        await session.commit()


@pytest.fixture
async def configured(client, monkeypatch, tmp_path):
    """Starts the api, and stops it again, over the providers written to the providers file (none for None) and the
    registry as the test left it, empty unless the test registered something; the settings are read afresh around it.
    Returns the application, whose module that gives a model reads the test's database."""
    await empty_the_registry(client)

    async def start(providers: str | None):
        path = tmp_path / "providers.toml"
        if providers is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(providers, encoding="utf-8")
        monkeypatch.setenv("WIKI_PROVIDERS_FILE", str(path))
        get_settings.cache_clear()
        app = create_app()
        app.state.sessions = sessions_as(client.sessions, "api")
        app.state.model_giver = ModelGiver(app.state.sessions, data_keys=app.state.data_keys)
        app.state.now = client.clock
        async with app.router.lifespan_context(app):
            pass
        return app

    yield start
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture
async def admin(client) -> dict[str, str]:
    """A system administrator, signed in."""
    _, token = await signed_in_first_system_administrator(client)
    return auth_header(token)


async def listed(client, admin) -> dict[str, dict]:
    """The registry as a system administrator lists it, by provider name."""
    response = await client.get("/admin/providers", headers=admin)
    assert response.status_code == 200, response.text
    return {provider["name"]: provider for provider in response.json()}


def a_key_file(tmp_path, key: str = "sk-the-secret-key") -> str:
    path = tmp_path / "openai.key"
    path.write_text(key, encoding="utf-8")
    return path.as_posix()


async def test_the_wiki_starts_with_the_example_configuration(configured, client, admin):
    example = Path(__file__).parents[1] / "providers.example.toml"

    await configured(example.read_text(encoding="utf-8"))

    assert list(await listed(client, admin)) == ["ollama", "reranking", "checking"]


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
    ],
)
async def test_an_inconsistent_file_is_refused_on_import_naming_the_problem_and_nothing_is_registered(
    configured, client, admin, providers, refusal
):
    with pytest.raises(ProvidersRefused) as refused:
        await configured(providers)

    assert refusal in str(refused.value)
    assert await listed(client, admin) == {}


@pytest.mark.parametrize(
    "providers, registered",
    [
        (
            LOCAL.replace(
                "default = true },\n]",
                'default = true },\n    { name = "nomic-embed-text", purpose = "embedding", dimensions = 768 },\n]',
            ),
            ["local", "reranking", "checking"],
        ),
        (
            LOCAL + OLLAMA.replace('name = "local"', 'name = "local-too"').replace(", default = true", ""),
            ["local", "reranking", "checking", "local-too"],
        ),
    ],
    ids=["of one provider", "of another provider"],
)
async def test_a_file_with_a_second_on_premises_embedding_model_is_imported(
    configured, client, admin, providers, registered
):
    await configured(providers)

    assert list(await listed(client, admin)) == registered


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
        (
            LOCAL + OLLAMA.replace("default = true", "default = false"),
            'Provider "local": another provider has its name',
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
        "two providers of one name",
    ],
)
async def test_a_file_without_one_on_premises_reranking_and_checking_model_with_its_limit_is_refused_on_import(
    configured, client, admin, providers, refusal
):
    with pytest.raises(ProvidersRefused) as refused:
        await configured(providers)

    assert refusal in str(refused.value)
    assert await listed(client, admin) == {}


async def test_the_first_start_imports_the_file_and_gives_the_reranking_and_checking_models_with_their_limits(
    configured, client, admin
):
    app = await configured(LOCAL + CLOUD.format(key_file=""))

    assert list(await listed(client, admin)) == ["local", "reranking", "checking", "openai"]
    await app.state.model_giver.refresh()
    reranking, checking = app.state.model_giver.reranking_model(), app.state.model_giver.checking_model()
    assert (reranking.provider, reranking.name, reranking.limit) == ("reranking", "BAAI/bge-reranker-v2-m3", 0.25)
    assert (checking.provider, checking.name, checking.limit) == ("checking", "mdeberta-nli", 0.75)


async def test_a_later_start_with_a_changed_file_changes_nothing_and_warns_naming_the_file(
    configured, client, admin, caplog
):
    await configured(LOCAL + CLOUD.format(key_file=""))
    before = await listed(client, admin)

    with caplog.at_level(logging.WARNING, logger="course_work.services.ai.registry"):
        await configured(LOCAL.replace("qwen3:4b", "qwen3:8b"))

    assert await listed(client, admin) == before
    [warning] = [r.getMessage() for r in caplog.records if r.name == "course_work.services.ai.registry"]
    assert "providers.toml is ignored" in warning
    # Not even a broken file is read again.
    await configured("this is no toml [")
    assert await listed(client, admin) == before


async def test_a_provider_switched_off_before_the_import_stays_switched_off(configured, client, admin):
    async with client.sessions() as session:
        session.add(SwitchedOffProvider(provider="openai"))
        await session.commit()

    await configured(LOCAL + CLOUD.format(key_file=""))

    switched = await listed(client, admin)
    assert (switched["openai"]["switched_on"], switched["local"]["switched_on"]) == (False, True)
    assert (await client.post("/admin/providers/openai/switch-on", headers=admin)).status_code == 200
    assert (await listed(client, admin))["openai"]["switched_on"] is True


@pytest.mark.parametrize("variable", ["LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"])
async def test_the_wiki_refuses_to_start_while_request_tracing_to_an_outside_service_is_switched_on(
    configured, monkeypatch, variable
):
    monkeypatch.setenv(variable, "true")

    with pytest.raises(ProvidersRefused, match=f"Request tracing to an outside service is switched on \\({variable}\\)"):
        await configured(LOCAL)


async def test_an_access_key_is_imported_encrypted_and_never_shown(configured, client, admin, tmp_path):
    app = await configured(LOCAL + CLOUD.format(key_file=a_key_file(tmp_path, "sk-the-secret-key")))

    listing = await client.get("/admin/providers", headers=admin)
    assert {p["name"]: p["access_key_set"] for p in listing.json()}["openai"] is True
    assert {p["name"]: p["access_key_set"] for p in listing.json()}["local"] is False
    assert "sk-the-secret-key" not in listing.text
    await app.state.model_giver.refresh()
    assert "sk-the-secret-key" not in repr(app.state.model_giver.providers)


async def _key_a_client_is_built_with(client, data_keys: DataKeys) -> list[str | None]:
    """The access key the client of the cloud provider's answering model is built with, for a hub that answers by it,
    by a module that gives a model under the worker's account and `data_keys`."""
    hub = await hub_with_editor(client, policy="any_configured_provider")
    async with client.sessions() as session:
        await session.execute(
            update(Hub).where(Hub.id == hub.id).values(answering_provider="openai", answering_model="gpt-4o-mini")
        )
        await session.commit()
    built = []

    def build(provider, model, use):
        built.append(provider.key)
        return build_client(provider, model, use)

    given = await ModelGiver(sessions_as(client.sessions, "worker"), data_keys=data_keys, build=build).model(
        hub.id, Use.answering
    )
    assert "sk-the-secret-key" not in repr(given.model) + str(given.model)
    return built


async def test_a_client_is_built_with_the_decrypted_key_and_logs_it_nowhere(configured, client, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    await configured(LOCAL + CLOUD.format(key_file=a_key_file(tmp_path, "sk-the-secret-key")))

    assert await _key_a_client_is_built_with(client, get_settings().required_data_keys()) == ["sk-the-secret-key"]
    assert "sk-the-secret-key" not in caplog.text


async def test_the_re_encrypt_command_re_encrypts_the_access_keys_to_the_newest_data_key(configured, client, tmp_path):
    await configured(LOCAL + CLOUD.format(key_file=a_key_file(tmp_path, "sk-the-secret-key")))
    key_2 = key_line(2)
    both, only_2 = DataKeys.parse(f"{os.environ['WIKI_DATA_KEYS']}\n{key_2}"), DataKeys.parse(key_2)
    api, attachments = sessions_as(client.sessions, "api"), tmp_path / "attachments"
    attachments.mkdir()
    assert await missing_keys(api, storage=FileStorage(attachments, only_2), data_keys=only_2) == [1]

    done = await re_encrypt(api, storage=FileStorage(attachments, both), data_keys=both)

    assert done.access_keys == 1
    assert await missing_keys(api, storage=FileStorage(attachments, only_2), data_keys=only_2) == []
    assert await _key_a_client_is_built_with(client, only_2) == ["sk-the-secret-key"]


async def test_with_no_registry_and_no_file_the_wiki_starts_and_refuses_questions_saying_no_model_is_registered(
    configured, client, caplog
):
    await configured(LOCAL)
    hub = await hub_with_editor(client)
    await empty_the_registry(client)

    with caplog.at_level(logging.WARNING, logger="course_work.services.ai.registry"):
        await configured(None)

    assert any("No model is registered" in r.getMessage() for r in caplog.records)
    started = await client.post("/chat/sessions", headers=hub.viewer, json={"hub_id": hub.id})
    assert (started.status_code, started.json()["detail"]) == (403, NO_MODEL_REGISTERED)
    listing = await client.get("/admin/providers", headers=hub.admin)
    assert (listing.status_code, listing.json()) == (200, [])
    # The hub is still read and changed.
    assert (await client.get(f"/hubs/{hub.id}", headers=hub.viewer)).status_code == 200
