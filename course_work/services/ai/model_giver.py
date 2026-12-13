"""The module that gives a model: the only place a model is built (FR-17, FR-18, docs/adr/0014, docs/adr/0017).

It is asked with a hub and a use immediately before each request to a provider, each batch of a large document's
passages included, and again once a batch returns (`still_permits`), whose result is used only if so. It answers
with the model, its provider's name, its own name and its provider's location, or refuses (`ModelRefused`). It reads the
registry (`registry`, docs/adr/0027), the hub's model policy and models and the switched-off providers from the database
at each call and checks the rule itself: a model is permitted in a
hub when its provider is switched on and either on-premises or the hub's policy is "any configured provider". It also
sets a hub's policy and embedding model when the hub is created, and its answering model for the hub's settings, by
that rule. The reranking model and the checking model it gives for the whole installation, asked with no hub: no hub
chooses them and model policy does not apply to them, both being on premises.

Its synchronous questions (`chosen`, `choosable`, the installation's models, ...) are answered from the registry as
last read: at each call above, and by `refresh`, which the api does at the start of every request that asks them.
With no model registered, no model is given (`NoModelRegistered`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work import security_events
from course_work.data_keys import DataKeys
from course_work.models import Hub, ModelPolicy, User
from course_work.security_events import EventType, ObjectType
from course_work.services.assistant_settings import ASSISTANT

from . import registry
from .factory import InstallationUse, Use, build_client
from .providers import Location, Model, Provider, Purpose, default

class Choice(NamedTuple):
    """A registered model as a hub names it: its provider's name and its own."""

    provider: str
    name: str


_PURPOSE: dict[Use, Purpose] = {Use.answering: "answering", Use.embedding: "embedding"}
# A hub's answering model where its row names none, as a change sets it and a record of a change names it.
INSTALLATION_DEFAULT = "installation_default"
# The model setting a hub administrator changes, as a record of a change names it.
ANSWERING_MODEL = "answering_model"
# The model setting the system pins when the default embedding model changes, as a record of a change names it.
EMBEDDING_MODEL = "embedding_model"
# The columns of the hub's row that name its model for each use: the provider's name and the model's.
_COLUMNS: dict[Use, tuple[str, str]] = {use: (f"{use.value}_provider", f"{use.value}_model") for use in Use}


def stored_choice(hub: Hub, use: Use) -> Choice | None:
    """The model the hub's row names for `use`; None where it names none."""
    provider, model = (getattr(hub, column) for column in _COLUMNS[use])
    return None if model is None else Choice(provider, model)


def store_choice(hub: Hub, use: Use, choice: Choice | None) -> None:
    """Name `choice` for `use` in the hub's row, or none."""
    for column, value in zip(_COLUMNS[use], choice or (None, None)):
        setattr(hub, column, value)


def stored_name(hub: Hub, use: Use) -> str:
    """The hub's model for `use` as its row stores it, named for a record: a model by provider and name, or
    `INSTALLATION_DEFAULT` where the row names none."""
    choice = stored_choice(hub, use)
    return INSTALLATION_DEFAULT if choice is None else f"{choice.provider}/{choice.name}"


def default_choice(providers: tuple[Provider, ...], use: Use) -> Choice:
    """The installation's default model for `use` among the registered `providers`; `NoModelRegistered` with none."""
    provider, model = _default(providers, _PURPOSE[use])
    return Choice(provider.name, model.name)


def _default(providers: tuple[Provider, ...], purpose: Purpose) -> tuple[Provider, Model]:
    try:
        return default(providers, purpose)
    except IndexError:
        raise NoModelRegistered() from None


async def record_change(
    session: AsyncSession, hub_id: UUID, setting: str, before: str, after: str, *, by: User | None
) -> None:
    """Record a change of the hub's model `setting` from `before` to `after` by the user `by`, or by the system for
    None: a security event, kept with the change when the caller commits it (SR-14)."""
    await security_events.record(
        session,
        EventType.hub_model_changed,
        actor=by,
        target=(ObjectType.hub, hub_id),
        hub=hub_id,
        details={"setting": setting, "before": before, "after": after, "by_system": by is None},
    )


class ModelRefused(Exception):
    """No model is given: the hub does not exist, or names a model that is not registered for the use, or one its
    policy does not permit. `str()` says which, naming no key."""


# What a question is refused with while no model is registered, and what the providers page says.
NO_MODEL_REGISTERED = (
    "No question can be answered: no model is registered. A system administrator registers the providers and their "
    "models on the administration page."
)


class NoModelRegistered(ModelRefused):
    """The registry has no default model for a use: no model is registered."""

    def __init__(self):
        super().__init__(NO_MODEL_REGISTERED)


@dataclass(frozen=True)
class GivenModel:
    """A model given for a hub and a use, with what an answer is attributed by."""

    model: Any
    provider: str
    name: str
    location: Location
    # The reranking model's relevance limit, the checking model's checking limit; None for a hub's model.
    limit: float | None = None


def permitted(policy: ModelPolicy, provider: Provider, switched_off: frozenset[str]) -> bool:
    """Whether a hub under `policy` may use the models of `provider`, the providers named in `switched_off` being
    switched off."""
    return provider.name not in switched_off and (
        provider.location == "on_premises" or policy is ModelPolicy.any_configured_provider
    )


async def switched_off(session: AsyncSession) -> frozenset[str]:
    """The names of the providers a system administrator has switched off, as the database holds them now."""
    return await registry.switched_off(session)


class ModelGiver:
    """Gives the model a hub uses for a use.

    sessions   the database the registry and the hubs are read from, at each call
    data_keys  what an access key is decrypted with, only to build a client
    build      builds a model's client (`factory.build_client`); tests hand in fakes
    providers  the registry until it is first read
    """

    def __init__(
        self,
        sessions: async_sessionmaker,
        *,
        data_keys: DataKeys | None = None,
        build: Callable[[Provider, str, Use | InstallationUse], Any] = build_client,
        providers: tuple[Provider, ...] = (),
    ):
        # The registry as last read.
        self.providers = providers
        self._sessions = sessions
        self._data_keys = data_keys
        self._build = build

    async def refresh(self, session: AsyncSession | None = None) -> None:
        """Read the registry afresh, through `session` or a session of its own."""
        if session is not None:
            self.providers = await registry.read(session)
            return
        async with self._sessions() as own:
            self.providers = await registry.read(own)

    def no_model_registered(self) -> bool:
        """Whether no question can be answered for want of a registered model: no default answering or embedding
        model."""
        defaults = {model.purpose for provider in self.providers for model in provider.models if model.default}
        return not defaults >= set(_PURPOSE.values())

    def _client(self, provider: Provider, name: str, use: Use | InstallationUse) -> Any:
        """The client of `provider`'s model `name`, built with its access key decrypted."""
        if provider.encrypted_key is not None and self._data_keys is not None:
            provider = replace(provider, key=registry.key_of(provider, self._data_keys), encrypted_key=None)
        return self._build(provider, name, use)

    async def model(self, hub_id: UUID, use: Use) -> GivenModel:
        """The model the hub `hub_id` uses for `use`; `ModelRefused` when there is none it may use."""
        provider, registered = await self._given(hub_id, use)
        if use is Use.answering:
            # Built to hold the prompt's token budget in force, a client for each budget.
            async with self._sessions() as session:
                budget = (await ASSISTANT.get(session))["prompt_max_tokens"]
            provider = replace(provider, prompt_max_tokens=budget)
        return GivenModel(
            model=self._client(provider, registered.name, use),
            provider=provider.name,
            name=registered.name,
            location=provider.location,
        )

    def reranking_model(self) -> GivenModel:
        """The installation's reranking model, with its relevance limit: the same for every hub, which chooses none,
        and outside model policy, being on premises (docs/adr/0023)."""
        return self._installation_model(InstallationUse.reranking)

    def checking_model(self) -> GivenModel:
        """The installation's checking model, with its checking limit, as `reranking_model` is given."""
        return self._installation_model(InstallationUse.checking)

    def _installation_model(self, use: InstallationUse) -> GivenModel:
        provider, registered = _default(self.providers, use.value)
        return GivenModel(
            model=self._client(provider, registered.name, use),
            provider=provider.name,
            name=registered.name,
            location=provider.location,
            limit=registered.limit,
        )

    async def still_permits(self, hub_id: UUID, use: Use, given: GivenModel) -> bool:
        """Whether the model `given` for `use` is still permitted in the hub `hub_id`, building nothing: asked when a
        request to it returns, whose answer is used only if so, since its provider may have been switched off while
        it was in flight (docs/adr/0017)."""
        try:
            await self._given(hub_id, use, Choice(given.provider, given.name))
        except ModelRefused:
            return False
        return True

    async def _given(self, hub_id: UUID, use: Use, choice: Choice | None = None) -> tuple[Provider, Model]:
        """The registered model `choice`, or the hub's for `use` where None, if the hub may use it now."""
        async with self._sessions() as session:
            hub = await session.get(Hub, hub_id)
            off = await switched_off(session)
            self.providers = await registry.read(session)
        if hub is None:
            raise ModelRefused(f"Hub {hub_id} does not exist")
        return self._permitted(hub.model_policy, choice or self.chosen(hub, use), use, off)

    def is_without_embedding_model(self, hub: Hub, off: frozenset[str]) -> bool:
        """Whether the hub is without its embedding model, the providers in `off` switched off: the model is no longer
        registered, or not permitted, its provider switched off among them (GLOSSARY "Hub without its embedding
        model"). Derived at every call, never stored."""
        return self.is_without(hub.model_policy, stored_choice(hub, Use.embedding), off)

    def is_without(self, policy: ModelPolicy, embedding: Choice | None, off: frozenset[str]) -> bool:
        """`is_without_embedding_model` for a hub under `policy` whose row names `embedding`, or none for the
        installation's default."""
        try:
            self._permitted(policy, embedding or default_choice(self.providers, Use.embedding), Use.embedding, off)
        except ModelRefused:
            return True
        return False

    def chosen(self, hub: Hub, use: Use) -> Choice:
        """The model the hub's row names for `use`, permitted or not: the installation's default where it names
        none."""
        if (stored := stored_choice(hub, use)) is not None:
            return stored
        return default_choice(self.providers, use)

    def choosable(self, policy: ModelPolicy, off: frozenset[str]) -> list[tuple[Provider, Model]]:
        """The registered models a hub under `policy` may choose among, the providers in `off` switched off."""
        return [
            (provider, model)
            for provider in self.providers
            if permitted(policy, provider, off)
            for model in provider.models
        ]

    def set_at_creation(self, hub: Hub, policy: ModelPolicy, embedding: Choice | None, off: frozenset[str]) -> None:
        """Give a hub being created its policy and its embedding model, which nothing changes afterwards
        (docs/adr/0017): `embedding` a registered embedding model the policy permits, its provider not in `off`, or
        `None` for the installation's default; `ModelRefused` otherwise. The embedding model is stored by name, the
        default's too."""
        embedding = embedding or default_choice(self.providers, Use.embedding)
        self._permitted(policy, embedding, Use.embedding, off)
        hub.model_policy = policy
        store_choice(hub, Use.embedding, embedding)

    def choose(self, hub: Hub, choice: Choice | None, off: frozenset[str]) -> None:
        """Set the hub's answering model to `choice`, a registered answering model that the hub's policy permits, its
        provider not in `off`, or `ModelRefused`. `None` sets it to the installation's default, which the hub then
        follows."""
        if choice is not None:
            self._permitted(hub.model_policy, choice, Use.answering, off)
        store_choice(hub, Use.answering, choice)

    def is_registered(self, choice: Choice, use: Use) -> bool:
        """Whether `choice` is a model the configuration registers for `use`, permitted anywhere or not."""
        return self._registered(choice, use) is not None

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
        self, policy: ModelPolicy, choice: Choice, use: Use, off: frozenset[str]
    ) -> tuple[Provider, Model]:
        named = f'"{choice.name}" of provider "{choice.provider}"'
        found = self._registered(choice, use)
        if found is None:
            raise ModelRefused(f"{named} is not a registered {_PURPOSE[use]} model")
        if choice.provider in off:
            raise ModelRefused(f"{named} is not permitted: its provider is switched off")
        if not permitted(policy, found[0], off):
            raise ModelRefused(f"{named} is not permitted by the hub's model policy")
        return found
