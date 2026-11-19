"""The module that gives a model: the only place a model is built (FR-17, FR-18, docs/adr/0014).

It is asked with a hub and a use immediately before each request to a provider, and answers with the model, its
provider's name, its own name and its provider's location, or refuses (`ModelRefused`). It reads the hub's model
policy and models and the switched-off providers at each call and checks the rule itself: a model is permitted in a
hub when its provider is switched on and either on-premises or the hub's policy is "any configured provider". It also
changes a hub's policy and models by that rule, for the hub's settings.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.models import Hub, HubModelPolicy, SwitchedOffProvider

from .factory import Use, build_client
from .providers import Location, Model, Provider, Purpose, default

# A registered model as a hub names it: its provider's name and its own.
Choice = tuple[str, str]

_PURPOSE: dict[Use, Purpose] = {Use.answering: "answering", Use.embedding: "embedding", Use.scan: "answering"}


class ModelRefused(Exception):
    """No model is given: the hub does not exist, or names a model that is not registered for the use, or one its
    policy does not permit. `str()` says which, naming no key."""


@dataclass(frozen=True)
class GivenModel:
    """A model given for a hub and a use, with what an answer is attributed by."""

    model: Any
    provider: str
    name: str
    location: Location


def permitted(policy: HubModelPolicy, provider: Provider, switched_off: frozenset[str]) -> bool:
    """Whether a hub under `policy` may use the models of `provider`, the providers named in `switched_off` being
    switched off."""
    return provider.name not in switched_off and (
        provider.location == "on_premises" or policy is HubModelPolicy.any_configured_provider
    )


async def switched_off(session: AsyncSession) -> frozenset[str]:
    """The names of the providers a system administrator has switched off, as the database holds them now."""
    return frozenset(await session.scalars(select(SwitchedOffProvider.provider)))


class ModelPolicy:
    """Gives the model a hub uses for a use.

    providers  the registered providers (`providers.installation_providers`), read at each call
    sessions   the database the hubs are read from, at each call
    build      builds a model's client (`factory.build_client`); tests hand in fakes
    """

    def __init__(
        self,
        providers: tuple[Provider, ...],
        sessions: async_sessionmaker,
        *,
        build: Callable[[Provider, str, Use], Any] = build_client,
    ):
        self.providers = providers
        self._sessions = sessions
        self._build = build

    async def model(self, hub_id: UUID, use: Use) -> GivenModel:
        """The model the hub `hub_id` uses for `use`; `ModelRefused` when there is none it may use."""
        async with self._sessions() as session:
            hub = await session.get(Hub, hub_id)
            off = await switched_off(session)
        if hub is None:
            raise ModelRefused(f"Hub {hub_id} does not exist")
        provider, registered = self._permitted(hub.model_policy, self.chosen(hub, use), use, off)
        return GivenModel(
            model=self._build(provider, registered.name, use),
            provider=provider.name,
            name=registered.name,
            location=provider.location,
        )

    def chosen(self, hub: Hub, use: Use) -> Choice:
        """The model the hub's row names for `use`, permitted or not: the installation's default where it names no
        answering or embedding model, the answering model where it names no scan's model."""
        if use is Use.scan and hub.scan_model is not None:
            return hub.scan_provider, hub.scan_model
        named = (hub.embedding_provider, hub.embedding_model) if use is Use.embedding else (
            hub.answering_provider, hub.answering_model
        )
        if named[1] is not None:
            return named
        provider, model = default(self.providers, _PURPOSE[use])
        return provider.name, model.name

    def choosable(self, policy: HubModelPolicy, off: frozenset[str]) -> list[tuple[Provider, Model]]:
        """The registered models a hub under `policy` may choose among, the providers in `off` switched off."""
        return [
            (provider, model)
            for provider in self.providers
            if permitted(policy, provider, off)
            for model in provider.models
        ]

    def set_policy(self, hub: Hub, policy: HubModelPolicy) -> None:
        """Set the hub's policy. "Local only" replaces, in the same act, every model of the hub that is not
        on-premises with the installation's default; "any configured provider" changes no model."""
        hub.model_policy = policy
        if policy is not HubModelPolicy.local_only:
            return
        if not self._on_premises(hub, Use.answering):
            hub.answering_provider = hub.answering_model = None
        if not self._on_premises(hub, Use.embedding):
            hub.embedding_provider = hub.embedding_model = None
        if hub.scan_model is not None and not self._on_premises(hub, Use.scan):
            provider, model = default(self.providers, "answering")
            hub.scan_provider, hub.scan_model = provider.name, model.name

    def choose(self, hub: Hub, use: Use, choice: Choice | None, off: frozenset[str]) -> None:
        """Set the hub's model for `use` to `choice`, a registered model of its purpose that the hub's policy
        permits, its provider not in `off`, or `ModelRefused`. `None` sets the scan's model to the answering model. A
        new embedding model puts the hub under maintenance once its caller writes the rebuild work
        (`services.maintenance`)."""
        if choice is not None:
            self._permitted(hub.model_policy, choice, use, off)
        provider, model = choice or (None, None)
        if use is Use.answering:
            hub.answering_provider, hub.answering_model = provider, model
        elif use is Use.scan:
            hub.scan_provider, hub.scan_model = provider, model
        else:
            hub.embedding_provider, hub.embedding_model = provider, model

    def _on_premises(self, hub: Hub, use: Use) -> bool:
        provider = self._registered(self.chosen(hub, use), use)
        return provider is not None and provider[0].location == "on_premises"

    def _registered(self, choice: Choice, use: Use) -> tuple[Provider, Model] | None:
        return next(
            (
                (provider, model)
                for provider in self.providers
                for model in provider.models
                if (provider.name, model.name) == choice and model.purpose == _PURPOSE[use]
            ),
            None,
        )

    def _permitted(
        self, policy: HubModelPolicy, choice: Choice, use: Use, off: frozenset[str]
    ) -> tuple[Provider, Model]:
        named = f'"{choice[1]}" of provider "{choice[0]}"'
        found = self._registered(choice, use)
        if found is None:
            raise ModelRefused(f"{named} is not a registered {_PURPOSE[use]} model")
        if choice[0] in off:
            raise ModelRefused(f"{named} is not permitted: its provider is switched off")
        if not permitted(policy, found[0], off):
            raise ModelRefused(f"{named} is not permitted by the hub's model policy")
        return found
