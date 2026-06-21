from __future__ import annotations

import importlib
import time
from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel

from course_work.config import get_settings

from .crypto import decrypt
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


async def get_user_llm(session: Any, user_id: Any) -> BaseChatModel | None:
    from sqlalchemy import select
    from course_work.models import UserAISettings

    user_settings = await session.get(UserAISettings, user_id)
    if user_settings and user_settings.llm_provider:
        key = None
        if user_settings.llm_api_key_enc:
            key = decrypt(user_settings.llm_api_key_enc)
        provider = get_provider(user_settings.llm_provider)
        return build_llm(
            user_settings.llm_provider,
            user_settings.llm_model or "",
            api_key=key,
            base_url=provider.default_base_url,
            temperature=provider.default_temperature,
        )

    settings = get_settings()
    if settings.ai_llm_provider:
        return build_llm(
            settings.ai_llm_provider,
            settings.ai_llm_model or "",
            api_key=settings.ai_llm_api_key,
            base_url=settings.ai_llm_base_url,
            temperature=None,
        )
    return None


async def get_system_embedding(session: Any) -> Embeddings | None:
    from sqlalchemy import select
    from course_work.models import SystemAISettings

    row = await session.scalar(select(SystemAISettings).where(SystemAISettings.id == 1))
    if row and row.embedding_provider:
        key = None
        if row.embedding_api_key_enc:
            key = decrypt(row.embedding_api_key_enc)
        provider = get_provider(row.embedding_provider)
        return build_embedding(
            row.embedding_provider,
            row.embedding_model or "",
            api_key=key,
            base_url=provider.default_base_url,
        )

    settings = get_settings()
    if settings.ai_embedding_provider:
        return build_embedding(
            settings.ai_embedding_provider,
            settings.ai_embedding_model or "",
            api_key=settings.ai_embedding_api_key,
            base_url=settings.ai_embedding_base_url,
        )
    return None


async def get_current_embedding_dimension(session: Any) -> int | None:
    """Return the dimension of the currently configured embedding model.

    Looks up the model's known dimension from the provider registry.
    Falls back to measuring a test embedding if the model is unknown.
    """
    from sqlalchemy import select
    from course_work.models import SystemAISettings

    row = await session.scalar(select(SystemAISettings).where(SystemAISettings.id == 1))
    if row and row.embedding_provider and row.embedding_model:
        try:
            provider = get_provider(row.embedding_provider)
            model_info = next(
                (m for m in provider.embedding_models if m["name"] == row.embedding_model),
                None,
            )
            if model_info and model_info.get("dim"):
                return model_info["dim"]
        except ValueError:
            pass
        # Fallback: measure a test embedding
        emb = await get_system_embedding(session)
        if emb is not None:
            vec = await emb.aembed_query("test")
            return len(vec)

    settings = get_settings()
    if settings.ai_embedding_provider and settings.ai_embedding_model:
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
