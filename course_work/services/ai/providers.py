"""The installation's providers, read from one configuration file (FR-17), and the kinds of client the wiki has for them.

A provider is registered with a name, its kind (which client the wiki uses for it), its address, its location
(`on_premises` or `cloud`, declared, never guessed), the file that holds its access key, and its models, each with
its purpose (`answering`, `embedding`, `reranking` or `verification`); an embedding model with its dimensions and, if it
has one, its closeness limit (docs/adr/0016), an answering model with whether it refuses a request that names a
temperature. A cloud provider also carries the reference of its data-processing agreement and, outside the EEA, its
transfer mechanism. One on-premises answering model and one on-premises embedding model are marked `default = true`:
the installation's defaults. The reranking model and the checking model (`verification`) are one each for the whole
installation, at an on-premises provider of kind `tei`, marked `default = true` and carrying their `limit`: the
relevance limit and the checking limit (docs/adr/0022, docs/adr/0023).

The wiki keeps the path of a key file, never the key (SR-10); the key is read only when a client is built.
`providers.example.toml` shows the file.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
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
    # An embedding model's: the first question of a chat session whose nearest passage by meaning lies farther than
    # this cosine distance, and which word search finds nothing for, ends "not found" (docs/adr/0016). None: no such
    # step.
    closeness_limit: float | None = None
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
    """A provider, as the configuration registers it. `key_file` is the path of its key, never the key."""

    name: str
    kind: str
    address: str | None
    location: Location
    key_file: Path | None
    models: tuple[Model, ...]
    agreement: str | None = None
    transfer_mechanism: str | None = None


class ProvidersRefused(Exception):
    """The wiki refuses to start with the providers as they are configured. `str()` names the provider and the
    reason."""


def default(providers: tuple[Provider, ...], purpose: Purpose) -> tuple[Provider, Model]:
    """The installation's default model for `purpose`, with its provider."""
    return _defaults(providers, purpose)[0]


def _defaults(providers: tuple[Provider, ...], purpose: Purpose) -> list[tuple[Provider, Model]]:
    return [(p, m) for p in providers for m in p.models if m.purpose == purpose and m.default]


def installation_providers() -> tuple[Provider, ...]:
    """The providers of the installation's configuration file (`WIKI_PROVIDERS_FILE`); `ProvidersRefused` when the
    wiki must not start with them."""
    path = Path(get_settings().providers_file)
    return load_providers(path if path.is_absolute() else _PROJECT_ROOT / path)


def load_providers(path: Path) -> tuple[Provider, ...]:
    """The providers the file at `path` registers; `ProvidersRefused` when the wiki must not start with them, or
    while request tracing to an outside service is switched on in the process environment."""
    for variable in TRACING:
        if os.environ.get(variable, "").strip().lower() == "true":
            raise ProvidersRefused(
                f"Request tracing to an outside service is switched on ({variable}): it would send every prompt "
                "past the model policy. Switch it off."
            )
    try:
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("providers", [])
    except FileNotFoundError:
        raise ProvidersRefused(
            f"The configuration of providers {path} does not exist: write it after providers.example.toml."
        ) from None
    except tomllib.TOMLDecodeError as error:
        raise ProvidersRefused(f"The configuration of providers {path} cannot be read: {error}.") from None
    providers = tuple(_provider(entry, path.parent) for entry in entries)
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
    return providers


def _provider(entry: dict[str, Any], folder: Path) -> Provider:
    name = entry.get("name")
    if not name:
        raise ProvidersRefused("A provider has no name.")

    def refused(reason: str) -> ProvidersRefused:
        return ProvidersRefused(f'Provider "{name}": {reason}.')

    if entry.get("kind") not in KINDS:
        raise refused(f"its kind {entry.get('kind')!r} is none of {', '.join(KINDS)}")
    if entry.get("location") not in LOCATIONS:
        raise refused("its location must be declared, on_premises or cloud")
    key_file = None
    if entry.get("key_file"):
        # A relative path is taken from the folder of the configuration file.
        key_file = folder / entry["key_file"]
        if not key_file.is_file():
            raise refused(f"its key file {key_file} does not exist")
    if entry["location"] == "cloud" and not entry.get("agreement"):
        raise refused("a cloud provider needs the reference of its data-processing agreement (agreement)")
    if entry["location"] == "on_premises" and not entry.get("address"):
        # Left out, the address would be the kind's usual one, which may be another company's.
        raise refused("an on-premises provider needs its address")
    models = []
    for model in entry.get("models", []):
        if not model.get("name"):
            raise refused("one of its models has no name")
        purpose = model.get("purpose")
        if purpose not in PURPOSES + INSTALLATION_PURPOSES:
            raise refused(
                f'its model "{model["name"]}" has no purpose, answering, embedding, reranking or verification'
            )
        if entry["kind"] == "tei" and purpose not in INSTALLATION_PURPOSES:
            raise refused(
                f'a provider of kind tei serves reranking and verification models only, not its {purpose} model '
                f'"{model["name"]}"'
            )
        if entry["kind"] != "tei" and purpose in INSTALLATION_PURPOSES:
            raise refused(f'its {purpose} model "{model["name"]}" needs a provider of kind tei')
        if purpose in INSTALLATION_PURPOSES and entry["location"] != "on_premises":
            raise refused(f'its {purpose} model "{model["name"]}" is at a cloud provider; it must be on premises')
        score_limit = model.get("limit")
        if purpose in INSTALLATION_PURPOSES and (
            isinstance(score_limit, bool) or not isinstance(score_limit, int | float) or not 0 <= score_limit <= 1
        ):
            raise refused(f'its {purpose} model "{model["name"]}" has no limit, a number from 0 to 1')
        dimensions = model.get("dimensions")
        if model["purpose"] == "embedding" and not (isinstance(dimensions, int) and dimensions > 0):
            raise refused(f'its embedding model "{model["name"]}" has no dimensions')
        if model["purpose"] == "embedding" and dimensions > MAX_EMBEDDING_DIM:
            raise refused(
                f'its embedding model "{model["name"]}" has {dimensions} dimensions, more than the '
                f"{MAX_EMBEDDING_DIM} the search index stores"
            )
        limit = model.get("closeness_limit")
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int | float) or not 0 < limit <= 2):
            raise refused(
                f'the closeness limit of its model "{model["name"]}" is not a cosine distance above 0, up to 2'
            )
        models.append(
            Model(
                model["name"],
                model["purpose"],
                dimensions,
                model.get("default") is True,
                closeness_limit=limit,
                takes_no_temperature=model.get("takes_no_temperature") is True,
                no_thinking=model.get("no_thinking") is True,
                limit=score_limit if purpose in INSTALLATION_PURPOSES else None,
            )
        )
    return Provider(
        name=name,
        kind=entry["kind"],
        address=entry.get("address"),
        location=entry["location"],
        key_file=key_file,
        models=tuple(models),
        agreement=entry.get("agreement"),
        transfer_mechanism=entry.get("transfer_mechanism"),
    )
