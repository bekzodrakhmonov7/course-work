"""The installation's providers (FR-17), the rules a registry of them keeps, and the kinds of client the wiki has for
them.

The registry lives in the database (`registry`, docs/adr/0027). The providers file (`providers.example.toml` shows it)
is read here only to import it on the first start with an empty registry. `check` holds the rules a registry keeps:
the file's on import and, from there, a registry saved on the administration page.

A provider is registered with a name, its kind (which client the wiki uses for it), its address, its location
(`on_premises` or `cloud`, declared, never guessed), its access key, and its models, each with
its purpose (`answering`, `embedding`, `reranking` or `verification`); an embedding model with its dimensions, an
answering model with whether it refuses a request that names a temperature. Registering a cloud provider is the system
administrator's statement that the organisation may send it text; a hub opts in only through its model policy
(docs/adr/0027). One on-premises answering model and one on-premises embedding model are marked `default = true`: the
installation's defaults. The reranking model and the checking model (`verification`) are one each for the whole
installation, at an on-premises provider of kind `tei`, marked `default = true` and carrying their `limit`: the
relevance limit and the checking limit (docs/adr/0022, docs/adr/0023).

An access key is kept encrypted with the data keys (SR-10, ADR-0026), never shown, and decrypted only when a client is
built.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from course_work.config import get_settings
from course_work.models import MAX_EMBEDDING_DIM

Purpose = Literal["answering", "embedding", "reranking", "verification"]
Location = Literal["on_premises", "cloud"]
# The purposes a hub has a model for, chosen under its model policy.
PURPOSES: tuple[Purpose, ...] = ("answering", "embedding")
# The purposes the installation has one model for, which no hub chooses and model policy does not touch: their text
# never leaves the organisation.
INSTALLATION_PURPOSES: tuple[Purpose, ...] = ("reranking", "verification")
LOCATIONS: tuple[Location, ...] = ("on_premises", "cloud")

# Switched on, each sends every prompt to a tracing service outside the wiki, past every check of the model policy.
TRACING = ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2")

_PROJECT_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Kind:
    """A kind of provider: the LangChain classes the wiki builds its clients with, and their arguments."""

    llm_class_path: str | None = None
    embedding_class_path: str | None = None
    default_base_url: str | None = None
    llm_model_kwarg: str = "model"
    llm_key_kwarg: str | None = "api_key"
    llm_base_url_kwarg: str | None = "base_url"
    embedding_model_kwarg: str = "model"
    embedding_key_kwarg: str | None = "api_key"
    embedding_base_url_kwarg: str | None = "base_url"
    # Whether its answering client must be asked to report the tokens of a streamed answer; the others report them
    # unasked.
    llm_asked_for_usage: bool = False
    # The argument that sets how many tokens its answering model holds, prompt and answer together, where the provider
    # would otherwise choose: Ollama's own default is smaller than the prompt may be, and it cuts a longer prompt
    # from the start, the instructions first.
    llm_context_kwarg: str | None = None


KINDS: dict[str, Kind] = {
    "openai": Kind(
        llm_class_path="langchain_openai:ChatOpenAI",
        embedding_class_path="langchain_openai:OpenAIEmbeddings",
        default_base_url="https://api.openai.com/v1",
        llm_asked_for_usage=True,
    ),
    "anthropic": Kind(
        llm_class_path="langchain_anthropic:ChatAnthropic",
    ),
    "google": Kind(
        llm_class_path="langchain_google_genai:ChatGoogleGenerativeAI",
        embedding_class_path="langchain_google_genai:GoogleGenerativeAIEmbeddings",
        llm_key_kwarg="google_api_key",
        embedding_key_kwarg="google_api_key",
    ),
    "ollama": Kind(
        llm_class_path="langchain_ollama:ChatOllama",
        embedding_class_path="langchain_ollama:OllamaEmbeddings",
        default_base_url="http://localhost:11434",
        llm_context_kwarg="num_ctx",
    ),
    # Hugging Face Text Embeddings Inference: one service holds one model, the reranking model or the checking model,
    # and the wiki talks to it itself (`tei`).
    "tei": Kind(),
}


@dataclass(frozen=True)
class Model:
    """A model of a provider, as the configuration registers it."""

    name: str
    purpose: Purpose
    dimensions: int | None = None
    default: bool = False
    # An answering model's: it refuses a request that names a temperature, so none is sent, answering or scanning;
    # otherwise both run at 0. Declared, never guessed from the name.
    takes_no_temperature: bool = False
    # An answering model of an on-premises runtime (Ollama) that reasons before it answers unless told not to, as Qwen3
    # does: with no_thinking it is asked to answer at once, answering or scanning. Declared, never guessed from the name.
    no_thinking: bool = False
    # A reranking model's relevance limit, a checking model's checking limit: a score from 0 to 1.
    limit: float | None = None


@dataclass(frozen=True)
class Provider:
    """A provider as it is registered. Its access key is never shown: `key` is the key itself, read from a key file on
    import, or decrypted only to build a client; `encrypted_key` is the key as the database keeps it."""

    name: str
    kind: str
    address: str | None
    location: Location
    models: tuple[Model, ...]
    key: str | None = field(default=None, repr=False)
    encrypted_key: str | None = field(default=None, repr=False)
    # The prompt's token budget an answering model is built to hold, with room for its answer, where the provider must
    # be told (an Ollama model): the wiki-wide one in force, given by the module that gives a model; the default
    # budget when None. Not registered.
    prompt_max_tokens: int | None = None

    @property
    def has_key(self) -> bool:
        return self.key is not None or self.encrypted_key is not None


class ProvidersRefused(Exception):
    """A registry of providers that breaks a rule, refused on import; or request tracing switched on, with which the
    wiki does not start. `str()` names the provider and the reason."""


def default(providers: tuple[Provider, ...], purpose: Purpose) -> tuple[Provider, Model]:
    """The installation's default model for `purpose`, with its provider."""
    return _defaults(providers, purpose)[0]


def _defaults(providers: tuple[Provider, ...], purpose: Purpose) -> list[tuple[Provider, Model]]:
    return [(p, m) for p in providers for m in p.models if m.purpose == purpose and m.default]


def providers_file() -> Path:
    """The path of the providers file (`WIKI_PROVIDERS_FILE`), imported on the first start with an empty registry."""
    path = Path(get_settings().providers_file)
    return path if path.is_absolute() else _PROJECT_ROOT / path


def installation_providers() -> tuple[Provider, ...]:
    """The providers of the providers file (`WIKI_PROVIDERS_FILE`); `ProvidersRefused` when it breaks a rule."""
    return load_providers(providers_file())


def refuse_tracing() -> None:
    """`ProvidersRefused` while request tracing to an outside service is switched on in the process environment: the
    api and the worker do not start with it."""
    for variable in TRACING:
        if os.environ.get(variable, "").strip().lower() == "true":
            raise ProvidersRefused(
                f"Request tracing to an outside service is switched on ({variable}): it would send every prompt "
                "past the model policy. Switch it off."
            )


def load_providers(path: Path) -> tuple[Provider, ...]:
    """The providers the file at `path` registers, each key read from its key file; `ProvidersRefused` when the file
    breaks a rule (`check`)."""
    try:
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("providers", [])
    except FileNotFoundError:
        raise ProvidersRefused(
            f"The configuration of providers {path} does not exist: write it after providers.example.toml."
        ) from None
    except tomllib.TOMLDecodeError as error:
        raise ProvidersRefused(f"The configuration of providers {path} cannot be read: {error}.") from None
    providers = tuple(_provider(entry, path.parent) for entry in entries)
    check(providers)
    return providers


def check(providers: tuple[Provider, ...]) -> None:
    """`ProvidersRefused`, naming the provider and the reason, unless the registry `providers` keeps every rule: each
    provider's own (`check_provider`), one name per provider, an on-premises default answering and embedding model,
    exactly one reranking and one checking model, and no on-premises embedding model besides the default."""
    names = [provider.name for provider in providers]
    for name in names:
        if names.count(name) > 1:
            raise ProvidersRefused(f'Provider "{name}": another provider has its name.')
    for provider in providers:
        check_provider(provider)
    for purpose in PURPOSES:
        defaults = _defaults(providers, purpose)
        if len(defaults) != 1 or defaults[0][0].location != "on_premises":
            raise ProvidersRefused(
                f"No on-premises default {purpose} model: mark exactly one {purpose} model of an on-premises "
                "provider with default = true."
            )
    for purpose in INSTALLATION_PURPOSES:
        registered = [(p, m) for p in providers for m in p.models if m.purpose == purpose]
        if len(registered) != 1:
            raise ProvidersRefused(
                f"The installation has exactly one {purpose} model, at an on-premises provider, marked default = true, "
                f"with its limit; {len(registered) or 'none'} {'are' if len(registered) > 1 else 'is'} registered."
            )
        [(provider, model)] = registered
        if not model.default:
            raise ProvidersRefused(
                f'Provider "{provider.name}": its {purpose} model "{model.name}" is not marked default = true; it is '
                "the installation's only one."
            )
    # The default embedding model is the only on-premises one (docs/adr/0017): another may be registered only for a
    # cloud provider.
    for provider in providers:
        for model in provider.models:
            if provider.location == "on_premises" and model.purpose == "embedding" and not model.default:
                raise ProvidersRefused(
                    f'Provider "{provider.name}": its embedding model "{model.name}" is a second on-premises '
                    "embedding model; the default is the only one, another may be registered only for a cloud "
                    "provider."
                )


def check_provider(provider: Provider) -> None:
    """`ProvidersRefused`, naming the provider and the reason, unless `provider` and its models keep the rules of one
    provider."""

    def refused(reason: str) -> ProvidersRefused:
        return ProvidersRefused(f'Provider "{provider.name}": {reason}.')

    if provider.kind not in KINDS:
        raise refused(f"its kind {provider.kind!r} is none of {', '.join(KINDS)}")
    if provider.location not in LOCATIONS:
        raise refused("its location must be declared, on_premises or cloud")
    if provider.location == "on_premises" and not provider.address:
        # Left out, the address would be the kind's usual one, which may be another company's.
        raise refused("an on-premises provider needs its address")
    for model in provider.models:
        purpose = model.purpose
        if purpose not in PURPOSES + INSTALLATION_PURPOSES:
            raise refused(f'its model "{model.name}" has no purpose, answering, embedding, reranking or verification')
        if provider.kind == "tei" and purpose not in INSTALLATION_PURPOSES:
            raise refused(
                f'a provider of kind tei serves reranking and verification models only, not its {purpose} model '
                f'"{model.name}"'
            )
        if provider.kind != "tei" and purpose in INSTALLATION_PURPOSES:
            raise refused(f'its {purpose} model "{model.name}" needs a provider of kind tei')
        if purpose in INSTALLATION_PURPOSES and provider.location != "on_premises":
            raise refused(f'its {purpose} model "{model.name}" is at a cloud provider; it must be on premises')
        score_limit = model.limit
        if purpose in INSTALLATION_PURPOSES and (
            isinstance(score_limit, bool) or not isinstance(score_limit, int | float) or not 0 <= score_limit <= 1
        ):
            raise refused(f'its {purpose} model "{model.name}" has no limit, a number from 0 to 1')
        dimensions = model.dimensions
        if purpose == "embedding" and (
            isinstance(dimensions, bool) or not isinstance(dimensions, int) or dimensions <= 0
        ):
            raise refused(f'its embedding model "{model.name}" has no dimensions')
        if purpose == "embedding" and dimensions > MAX_EMBEDDING_DIM:
            raise refused(
                f'its embedding model "{model.name}" has {dimensions} dimensions, more than the '
                f"{MAX_EMBEDDING_DIM} the search index stores"
            )


PROVIDER_KEYS = ("name", "kind", "address", "location", "key_file", "models")


def _provider(entry: dict[str, Any], folder: Path) -> Provider:
    """The provider an entry of the providers file registers, its key read from its key file; `ProvidersRefused` for
    what only a file can get wrong. The rules of a provider are `check_provider`'s."""
    name = entry.get("name")
    if not name:
        raise ProvidersRefused("A provider has no name.")

    def refused(reason: str) -> ProvidersRefused:
        return ProvidersRefused(f'Provider "{name}": {reason}.')

    for key in entry:
        if key not in PROVIDER_KEYS:
            # A setting the wiki does not know is never silently ignored.
            raise refused(f'"{key}" is not a setting of a provider')
    key = None
    if entry.get("key_file"):
        # A relative path is taken from the folder of the providers file.
        key_file = folder / entry["key_file"]
        if not key_file.is_file():
            raise refused(f"its key file {key_file} does not exist")
        key = key_file.read_text(encoding="utf-8").strip()
    models = []
    for model in entry.get("models", []):
        if not model.get("name"):
            raise refused("one of its models has no name")
        if "closeness_limit" in model:
            # An old setting is never silently ignored (docs/adr/0022).
            raise refused(
                f'its model "{model["name"]}" names a closeness limit, which the relevance limit replaces: remove '
                "closeness_limit and give the reranking model its limit"
            )
        purpose = model.get("purpose")
        models.append(
            Model(
                model["name"],
                purpose,
                model.get("dimensions") if purpose == "embedding" else None,
                model.get("default") is True,
                takes_no_temperature=model.get("takes_no_temperature") is True,
                no_thinking=model.get("no_thinking") is True,
                limit=model.get("limit") if purpose in INSTALLATION_PURPOSES else None,
            )
        )
    return Provider(
        name=name,
        kind=entry.get("kind"),
        address=entry.get("address"),
        location=entry.get("location"),
        models=tuple(models),
        key=key,
    )
