from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderInfo:
    id: str
    label: str
    llm_class_path: str | None = None
    embedding_class_path: str | None = None
    requires_key: bool = True
    key_env_hint: str = ""
    supports_base_url: bool = False
    default_base_url: str | None = None
    default_temperature: float | None = None
    llm_model_kwarg: str = "model"
    llm_key_kwarg: str | None = "api_key"
    llm_base_url_kwarg: str | None = "base_url"
    embedding_model_kwarg: str = "model"
    embedding_key_kwarg: str | None = "api_key"
    embedding_base_url_kwarg: str | None = "base_url"
    llm_models: list[str] = field(default_factory=list)
    embedding_models: list[dict[str, Any]] = field(default_factory=list)

    @property
    def has_llm(self) -> bool:
        return self.llm_class_path is not None

    @property
    def has_embedding(self) -> bool:
        return self.embedding_class_path is not None


_PROVIDERS: dict[str, ProviderInfo] = {
    "openai": ProviderInfo(
        id="openai",
        label="OpenAI",
        llm_class_path="langchain_openai:ChatOpenAI",
        embedding_class_path="langchain_openai:OpenAIEmbeddings",
        requires_key=True,
        key_env_hint="OPENAI_API_KEY",
        supports_base_url=True,
        default_base_url="https://api.openai.com/v1",
        default_temperature=0.7,
        llm_models=["gpt-5.5", "gpt-5.4", "gpt-5.4-mini", "gpt-5.4-nano"],
        embedding_models=[
            {"name": "text-embedding-3-small", "dim": 1536},
            {"name": "text-embedding-3-large", "dim": 3072},
        ],
    ),
    "anthropic": ProviderInfo(
        id="anthropic",
        label="Anthropic",
        llm_class_path="langchain_anthropic:ChatAnthropic",
        requires_key=True,
        key_env_hint="ANTHROPIC_API_KEY",
        default_temperature=1.0,
        llm_models=[
            "claude-fable-5",
            "claude-opus-4-8",
            "claude-sonnet-4-6",
            "claude-haiku-4-5",
        ],
    ),
    "google": ProviderInfo(
        id="google",
        label="Google Gemini",
        llm_class_path="langchain_google_genai:ChatGoogleGenerativeAI",
        embedding_class_path="langchain_google_genai:GoogleGenerativeAIEmbeddings",
        requires_key=True,
        key_env_hint="GOOGLE_API_KEY",
        llm_key_kwarg="google_api_key",
        embedding_key_kwarg="google_api_key",
        default_temperature=1.0,
        llm_models=[
            "gemini-3.5-flash",
            "gemini-3.1-pro-preview",
            "gemini-3-flash-preview",
            "gemini-3.1-flash-lite",
            "gemini-2.5-flash",
            "gemini-2.5-flash-lite",
            "gemini-2.5-pro",
        ],
        embedding_models=[
            {"name": "gemini-embedding-2", "dim": 3072},
            {"name": "gemini-embedding-001", "dim": 768},
        ],
    ),
    "ollama": ProviderInfo(
        id="ollama",
        label="Ollama (local)",
        llm_class_path="langchain_ollama:ChatOllama",
        embedding_class_path="langchain_ollama:OllamaEmbeddings",
        requires_key=False,
        key_env_hint="",
        supports_base_url=True,
        default_base_url="http://localhost:11434",
        default_temperature=0.7,
        llm_models=["llama3.1", "qwen2.5", "mistral", "llama3.3", "gemma2", "phi4"],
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


LLM_PROVIDERS: list[ProviderInfo] = [p for p in _PROVIDERS.values() if p.has_llm]
EMBEDDING_PROVIDERS: list[ProviderInfo] = [p for p in _PROVIDERS.values() if p.has_embedding]
ALL_PROVIDERS: list[ProviderInfo] = list(_PROVIDERS.values())
