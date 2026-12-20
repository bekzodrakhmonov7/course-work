"""Whether a provider serves a model, asked when a system administrator saves the model (docs/adr/0027).

Registering a model does not fetch it onto its provider: the wiki only asks the provider's list of models, with a short
wait, and turns a model missing from it, or a provider that cannot be asked, into a warning; the model is saved all the
same. Each kind lists its models its own way.
"""

import httpx

from .internal_authority import verification
from .providers import KINDS, Provider

TIMEOUT_SECONDS = 5.0

ANTHROPIC_ADDRESS = "https://api.anthropic.com"
GOOGLE_ADDRESS = "https://generativelanguage.googleapis.com"


class ModelAsker:
    """Asks providers which models they serve; `transport` is the network, tests hand in a fake."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport

    async def warning(self, provider: Provider, model: str, key: str | None) -> str | None:
        """None when `provider` lists `model`; otherwise the warning that says it does not, or could not be asked."""
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=TIMEOUT_SECONDS, verify=verification()
            ) as client:
                served = await _served(client, provider, key)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            return (
                f'The provider "{provider.name}" could not be asked whether it serves the model "{model}" '
                f"({type(error).__name__}); the model was saved all the same."
            )
        if model in served or f"{model}:latest" in served:
            return None
        return f'The provider "{provider.name}" does not serve the model "{model}"; the model was saved all the same.'


async def _served(client: httpx.AsyncClient, provider: Provider, key: str | None) -> set[str]:
    address = (provider.address or KINDS[provider.kind].default_base_url or "").rstrip("/")

    async def get(url: str, **kwargs) -> dict:
        response = await client.get(url, **kwargs)
        response.raise_for_status()
        return response.json()

    if provider.kind == "ollama":
        return {model["name"] for model in (await get(f"{address}/api/tags"))["models"]}
    if provider.kind == "tei":
        return {(await get(f"{address}/info"))["model_id"]}
    if provider.kind == "openai":
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        return {model["id"] for model in (await get(f"{address}/models", headers=headers))["data"]}
    if provider.kind == "anthropic":
        headers = {"x-api-key": key or "", "anthropic-version": "2023-06-01"}
        listed = await get(f"{address or ANTHROPIC_ADDRESS}/v1/models", headers=headers, params={"limit": 1000})
        return {model["id"] for model in listed["data"]}
    if provider.kind == "google":
        listed = await get(
            f"{address or GOOGLE_ADDRESS}/v1beta/models", headers={"x-goog-api-key": key or ""},
            params={"pageSize": 1000},
        )
        return {model["name"].removeprefix("models/") for model in listed["models"]}
    raise ValueError(f"no list of models for the kind {provider.kind}")
