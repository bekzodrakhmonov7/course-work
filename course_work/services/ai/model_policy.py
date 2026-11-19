"""The module that gives a model: the only place a model is built (FR-17, FR-18, docs/adr/0014).

It is asked with a hub and a use immediately before each request to a provider, and answers with the model, its
provider's name, its own name and its provider's location.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from .factory import Use, build_client
from .providers import Location, Provider, default


@dataclass(frozen=True)
class GivenModel:
    """A model given for a hub and a use, with what an answer is attributed by."""

    model: Any
    provider: str
    name: str
    location: Location


class ModelPolicy:
    """Gives the model a hub uses for a use.

    providers  the registered providers (`providers.installation_providers`), read at each call
    build      builds a model's client (`factory.build_client`); tests hand in fakes
    """

    def __init__(
        self,
        providers: tuple[Provider, ...],
        *,
        build: Callable[[Provider, str, Use], Any] = build_client,
    ):
        self.providers = providers
        self._build = build

    async def model(self, hub_id: UUID, use: Use) -> GivenModel:
        """The model the hub `hub_id` uses for `use`."""
        # Every hub uses the installation's defaults until hubs have a model policy of their own; the content scan is
        # made by the answering model.
        provider, registered = default(self.providers, "embedding" if use is Use.embedding else "answering")
        return GivenModel(
            model=self._build(provider, registered.name, use),
            provider=provider.name,
            name=registered.name,
            location=provider.location,
        )
