"""The installation's providers, read from one configuration file (FR-17), and the kinds of client the wiki has for them.

A provider is registered with a name, its kind (which client the wiki uses for it), its address, its location
(`on_premises` or `cloud`, declared, never guessed), the file that holds its access key, and its models, each with
its purpose (`answering` or `embedding`) and, for an embedding model, its dimensions. A cloud provider also carries
the reference of its data-processing agreement and, outside the EEA, its transfer mechanism. One on-premises
answering model and one on-premises embedding model are marked `default = true`: the installation's defaults.

The wiki keeps the path of a key file, never the key (SR-10); the key is read only when a client is built.
`providers.example.toml` shows the file.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from course_work.config import get_settings

Purpose = Literal["answering", "embedding"]
Location = Literal["on_premises", "cloud"]
PURPOSES: tuple[Purpose, ...] = ("answering", "embedding")
LOCATIONS: tuple[Location, ...] = ("on_premises", "cloud")

# Switched on, each sends every prompt to a tracing service outside the wiki, past every check of the model policy.
TRACING = ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2")

_PROJECT_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Kind:
    """A kind of provider: the LangChain classes the wiki builds its clients with, and their arguments."""

    id: str
    llm_class_path: str | None = None
    embedding_class_path: str | None = None
    default_base_url: str | None = None
    default_temperature: float | None = None
    llm_model_kwarg: str = "model"
    llm_key_kwarg: str | None = "api_key"
    llm_base_url_kwarg: str | None = "base_url"
    embedding_model_kwarg: str = "model"
    embedding_key_kwarg: str | None = "api_key"
    embedding_base_url_kwarg: str | None = "base_url"
    # The embedding models the wiki knows, with their dimensions.
    embedding_models: list[dict[str, Any]] = field(default_factory=list)


KINDS: dict[str, Kind] = {
    "openai": Kind(
        id="openai",
        llm_class_path="langchain_openai:ChatOpenAI",
        embedding_class_path="langchain_openai:OpenAIEmbeddings",
        default_base_url="https://api.openai.com/v1",
        default_temperature=0.7,
        embedding_models=[
            {"name": "text-embedding-3-small", "dim": 1536},
            {"name": "text-embedding-3-large", "dim": 3072},
        ],
    ),
    "anthropic": Kind(
        id="anthropic",
        llm_class_path="langchain_anthropic:ChatAnthropic",
        default_temperature=1.0,
    ),
    "google": Kind(
        id="google",
        llm_class_path="langchain_google_genai:ChatGoogleGenerativeAI",
        embedding_class_path="langchain_google_genai:GoogleGenerativeAIEmbeddings",
        llm_key_kwarg="google_api_key",
        embedding_key_kwarg="google_api_key",
        default_temperature=1.0,
        embedding_models=[
            {"name": "gemini-embedding-2", "dim": 3072},
            {"name": "gemini-embedding-001", "dim": 3072},
        ],
    ),
    "ollama": Kind(
        id="ollama",
        llm_class_path="langchain_ollama:ChatOllama",
        embedding_class_path="langchain_ollama:OllamaEmbeddings",
        default_base_url="http://localhost:11434",
        default_temperature=0.7,
        embedding_models=[
            {"name": "bge-m3", "dim": 1024},
            {"name": "nomic-embed-text", "dim": 768},
            {"name": "mxbai-embed-large", "dim": 1024},
            {"name": "snowflake-arctic-embed", "dim": 1024},
        ],
    ),
}


@dataclass(frozen=True)
class Model:
    """A model of a provider, as the configuration registers it."""

    name: str
    purpose: Purpose
    dimensions: int | None = None
    default: bool = False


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
    return next((p, m) for p in providers for m in p.models if m.purpose == purpose and m.default)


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
        defaults = [(p, m) for p in providers for m in p.models if m.purpose == purpose and m.default]
        if len(defaults) != 1 or defaults[0][0].location != "on_premises":
            raise ProvidersRefused(
                f"No on-premises default {purpose} model: mark exactly one {purpose} model of an on-premises "
                "provider with default = true."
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
    models = []
    for model in entry.get("models", []):
        if not model.get("name"):
            raise refused("one of its models has no name")
        if model.get("purpose") not in PURPOSES:
            raise refused(f'its model "{model["name"]}" has no purpose, answering or embedding')
        dimensions = model.get("dimensions")
        if model["purpose"] == "embedding" and not (isinstance(dimensions, int) and dimensions > 0):
            raise refused(f'its embedding model "{model["name"]}" has no dimensions')
        models.append(Model(model["name"], model["purpose"], dimensions, model.get("default") is True))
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
