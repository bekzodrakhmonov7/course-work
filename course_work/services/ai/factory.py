from __future__ import annotations

import importlib
import time
from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel

from course_work.config import Settings, get_settings

from .providers import get_provider

_CACHE: dict[str, tuple[Any, float]] = {}
_CACHE_TTL = 600


def _resolve_class(path: str) -> Any:
    module_name, _, attr = path.partition(":")
    mod = importlib.import_module(module_name)
    return getattr(mod, attr)


def _get_cached(key: str) -> Any | None:
    if key in _CACHE:
        instance, expiry = _CACHE[key]
        if time.time() < expiry:
            return instance
        del _CACHE[key]
    return None


def _set_cached(key: str, instance: Any) -> None:
    _CACHE[key] = (instance, time.time() + _CACHE_TTL)


def _cache_key(prefix: str, **parts: Any) -> str:
    items = [f"{k}={v}" for k, v in sorted(parts.items()) if v is not None]
    return f"{prefix}:{':'.join(items)}"


def build_llm(
    provider_id: str,
    model: str,
    api_key: str | None = None,
    base_url: str | None = None,
    temperature: float | None = None,
) -> BaseChatModel:
    provider = get_provider(provider_id)
    if not provider.llm_class_path:
        raise ValueError(f"Provider {provider_id} does not support LLMs")

    cache_key = _cache_key(
        "llm",
        provider=provider_id,
        model=model,
        key_hash=hash(api_key) if api_key else "none",
        base_url=base_url,
        temperature=temperature,
    )
    cached = _get_cached(cache_key)
    if cached:
        return cached

    cls = _resolve_class(provider.llm_class_path)
    kwargs: dict[str, Any] = {}
    kwargs[provider.llm_model_kwarg] = model
    if provider.llm_key_kwarg and api_key:
        kwargs[provider.llm_key_kwarg] = api_key
    if provider.llm_base_url_kwarg and base_url:
        kwargs[provider.llm_base_url_kwarg] = base_url
    if temperature is not None:
        kwargs["temperature"] = temperature

    instance = cls(**kwargs)
    _set_cached(cache_key, instance)
    return instance


def build_embedding(
    provider_id: str,
    model: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> Embeddings:
    provider = get_provider(provider_id)
    if not provider.embedding_class_path:
        raise ValueError(f"Provider {provider_id} does not support embeddings")

    cache_key = _cache_key(
        "emb",
        provider=provider_id,
        model=model,
        key_hash=hash(api_key) if api_key else "none",
        base_url=base_url,
    )
    cached = _get_cached(cache_key)
    if cached:
        return cached

    cls = _resolve_class(provider.embedding_class_path)
    kwargs: dict[str, Any] = {}
    kwargs[provider.embedding_model_kwarg] = model
    if provider.embedding_key_kwarg and api_key:
        kwargs[provider.embedding_key_kwarg] = api_key
    if provider.embedding_base_url_kwarg and base_url:
        kwargs[provider.embedding_base_url_kwarg] = base_url

    instance = cls(**kwargs)
    _set_cached(cache_key, instance)
    return instance


def _temperature(settings: Settings) -> float | None:
    """0, so the same question over the same sources is answered, and the same passage judged, the same way each
    time; none for a model that refuses a request naming one, which the installation says rather than the wiki guess."""
    return None if settings.ai_llm_takes_no_temperature else 0


def get_llm() -> BaseChatModel | None:
    """Build the LLM from WIKI_AI_LLM_* env vars. Returns None if not configured."""
    settings = get_settings()
    if not settings.ai_llm_provider:
        return None
    provider = get_provider(settings.ai_llm_provider)
    return build_llm(
        settings.ai_llm_provider,
        settings.ai_llm_model or "",
        api_key=settings.ai_llm_api_key,
        base_url=settings.ai_llm_base_url or provider.default_base_url,
        temperature=_temperature(settings),
    )


def get_scan_model() -> BaseChatModel | None:
    """The content scan's model: WIKI_AI_SCAN_MODEL of the answering provider, else the model that answers (FR-08).
    Returns None if no answering provider is configured."""
    settings = get_settings()
    if not settings.ai_llm_provider:
        return None
    provider = get_provider(settings.ai_llm_provider)
    return build_llm(
        settings.ai_llm_provider,
        settings.ai_scan_model or settings.ai_llm_model or "",
        api_key=settings.ai_llm_api_key,
        base_url=settings.ai_llm_base_url or provider.default_base_url,
        temperature=_temperature(settings),
    )


def get_embedding() -> Embeddings | None:
    """Build the embedding model from WIKI_AI_EMBEDDING_* env vars. Returns None if not configured."""
    settings = get_settings()
    if not settings.ai_embedding_provider:
        return None
    provider = get_provider(settings.ai_embedding_provider)
    return build_embedding(
        settings.ai_embedding_provider,
        settings.ai_embedding_model or "",
        api_key=settings.ai_embedding_api_key,
        base_url=settings.ai_embedding_base_url or provider.default_base_url,
    )


def get_embedding_dimension() -> int | None:
    """Return the dimension of the configured embedding model from the provider registry."""
    settings = get_settings()
    if not settings.ai_embedding_provider or not settings.ai_embedding_model:
        return None
    try:
        provider = get_provider(settings.ai_embedding_provider)
        model_info = next(
            (m for m in provider.embedding_models if m["name"] == settings.ai_embedding_model),
            None,
        )
        if model_info and model_info.get("dim"):
            return model_info["dim"]
    except ValueError:
        pass
    return None
