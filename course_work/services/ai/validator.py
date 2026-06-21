"""Validator: test LLM/embedding connectivity before saving settings."""

from course_work.models import MAX_EMBEDDING_DIM

from .factory import build_embedding, build_llm
from .providers import get_provider


class ProviderValidationError(Exception):
    """Raised when provider validation fails (bad key, bad model, no connectivity)."""


async def validate_llm(provider_id: str, model: str, api_key: str | None) -> None:
    """Build and ping an LLM to verify key + model + connectivity.

    Raises ProviderValidationError on failure.
    """
    provider = get_provider(provider_id)
    key = api_key if provider.requires_key else None
    base_url = provider.default_base_url
    temperature = provider.default_temperature

    llm = build_llm(
        provider_id,
        model,
        api_key=key,
        base_url=base_url,
        temperature=temperature,
    )
    try:
        from langchain_core.messages import HumanMessage

        await llm.ainvoke([HumanMessage(content="ping")])
    except Exception as exc:
        raise ProviderValidationError(f"{provider.label}: {exc}")


async def validate_embedding(provider_id: str, model: str, api_key: str | None) -> int:
    """Build and query an embedding model to verify key + model + connectivity.

    Rejects models whose dimension exceeds MAX_EMBEDDING_DIM (4096).
    Returns the actual dimension.
    Raises ProviderValidationError on failure.
    """
    provider = get_provider(provider_id)
    key = api_key if provider.requires_key else None
    base_url = provider.default_base_url

    embedding = build_embedding(
        provider_id,
        model,
        api_key=key,
        base_url=base_url,
    )
    try:
        vec = await embedding.aembed_query("test")
    except Exception as exc:
        raise ProviderValidationError(f"{provider.label}: {exc}")

    actual_dim = len(vec)
    if actual_dim > MAX_EMBEDDING_DIM:
        raise ProviderValidationError(
            f"This model produces {actual_dim}-dim vectors, which exceeds the "
            f"maximum supported dimension of {MAX_EMBEDDING_DIM}."
        )
    return actual_dim
