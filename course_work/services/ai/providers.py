from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderInfo:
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
    embedding_models: list[dict[str, Any]] = field(default_factory=list)


_PROVIDERS: dict[str, ProviderInfo] = {
    "openai": ProviderInfo(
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
    "anthropic": ProviderInfo(
        id="anthropic",
        llm_class_path="langchain_anthropic:ChatAnthropic",
        default_temperature=1.0,
    ),
    "google": ProviderInfo(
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
    "ollama": ProviderInfo(
        id="ollama",
        llm_class_path="langchain_ollama:ChatOllama",
        embedding_class_path="langchain_ollama:OllamaEmbeddings",
        default_base_url="http://localhost:11434",
        default_temperature=0.7,
        embedding_models=[
            {"name": "nomic-embed-text", "dim": 768},
            {"name": "mxbai-embed-large", "dim": 1024},
            {"name": "snowflake-arctic-embed", "dim": 1024},
        ],
    ),
}


def get_provider(provider_id: str) -> ProviderInfo:
    if provider_id not in _PROVIDERS:
        raise ValueError(f"Unknown provider: {provider_id}")
    return _PROVIDERS[provider_id]
