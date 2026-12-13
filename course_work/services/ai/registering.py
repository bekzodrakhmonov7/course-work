"""A system administrator registers providers and their models on the administration page (FR-17, docs/adr/0027).

A provider is registered with its name, kind, address, location and access key; afterwards only its address and access
key change, its kind and location never; the address of a TEI provider, which serves the reranking or checking model,
is the operator's and never changes either. A model is added to a provider and removed from it, a provider removed. Each
save keeps the rules of `providers.check`, each refusal its sentence; a registry that already broke a rule before the
save, an empty one being set up, is refused only a breach the save itself makes. Nothing a hub uses is removed: its
answering model, the installation's default included while the hub follows it, its embedding model, or the model of
its stored passages, archived hubs included. Every change is committed by the caller.
"""

from dataclasses import replace

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.data_keys import DataKeys
from course_work.database import upkeep
from course_work.models import Hub, PageChunk, RegisteredModel, RegisteredProvider

from . import registry
from .factory import Use
from .model_giver import Choice, stored_choice
from .providers import Model, Provider, ProvidersRefused, Purpose, check, default

# Left out of a change: kept as it is.
UNCHANGED = object()

NOT_CHANGEABLE = "A provider's kind and location never change once it is registered: register another provider."


class Refused(Exception):
    """A save that breaks a rule of the registry; `str()` says which."""


class NotFound(Exception):
    """No such provider, or no such model of it."""


class InUse(Exception):
    """A removal of what a hub uses; `str()` names the hubs."""


async def register_provider(session: AsyncSession, data_keys: DataKeys, provider: Provider) -> None:
    """Register `provider`, with no models, after those registered; `Refused` for one that breaks a rule."""
    await _keeps_the_rules(session, lambda providers: (*providers, provider))
    await registry.register(session, (provider,), data_keys)


async def change_provider(
    session: AsyncSession, data_keys: DataKeys, name: str, *, address=UNCHANGED, key=UNCHANGED
) -> None:
    """Change the address, the access key, or both, of the provider `name`; a key of None removes it."""
    row = await _row(session, name)
    if address is not UNCHANGED:
        if row.kind == "tei":
            raise Refused(f'Provider "{name}" serves the reranking or checking model: its address is the operator\'s.')
        await _keeps_the_rules(
            session, lambda providers: tuple(replace(p, address=address) if p.name == name else p for p in providers)
        )
        row.address = address
    if key is not UNCHANGED:
        row.access_key_encrypted = None if key is None else registry.encrypt_key(name, key, data_keys)


async def add_model(session: AsyncSession, name: str, model: Model) -> None:
    """Add `model` to the provider `name`; `Refused` for one that breaks a rule."""
    row = await _row(session, name)
    if any((m.name, m.purpose) == (model.name, model.purpose) for m in row.models):
        raise Refused(f'Provider "{name}": its {model.purpose} model "{model.name}" is registered already.')
    await _keeps_the_rules(
        session,
        lambda providers: tuple(replace(p, models=(*p.models, model)) if p.name == name else p for p in providers),
    )
    row.models.append(
        RegisteredModel(
            name=model.name,
            purpose=model.purpose,
            dimensions=model.dimensions,
            is_default=model.default,
            score_limit=model.limit,
            takes_no_temperature=model.takes_no_temperature,
            no_thinking=model.no_thinking,
        )
    )


async def remove_model(session: AsyncSession, name: str, model_name: str, purpose: str) -> None:
    """Remove the `purpose` model `model_name` of the provider `name`; `InUse` naming the hubs that use it."""
    row = await _row(session, name)
    if not any((m.name, m.purpose) == (model_name, purpose) for m in row.models):
        raise NotFound(f'Provider "{name}" has no {purpose} model "{model_name}".')
    hubs = await _hubs_using(session, name, lambda choice: choice == (name, model_name), purpose)
    if hubs:
        raise InUse(f'The {purpose} model "{model_name}" of provider "{name}" is used by the hubs {_names(hubs)}.')
    await _keeps_the_rules(
        session,
        lambda providers: tuple(
            replace(p, models=tuple(m for m in p.models if (m.name, m.purpose) != (model_name, purpose)))
            if p.name == name
            else p
            for p in providers
        ),
    )
    await session.execute(
        delete(RegisteredModel).where(
            RegisteredModel.provider_id == row.id,
            RegisteredModel.name == model_name,
            RegisteredModel.purpose == purpose,
        )
    )


async def remove_provider(session: AsyncSession, name: str) -> None:
    """Remove the provider `name` with its models; `InUse` naming the hubs that use any of them."""
    row = await _row(session, name)
    hubs = await _hubs_using(session, name, lambda choice: choice.provider == name)
    if hubs:
        raise InUse(f'The provider "{name}" is used by the hubs {_names(hubs)}.')
    await _keeps_the_rules(session, lambda providers: tuple(p for p in providers if p.name != name))
    await session.delete(row)


async def _row(session: AsyncSession, name: str) -> RegisteredProvider:
    row = await session.scalar(select(RegisteredProvider).where(RegisteredProvider.name == name))
    if row is None:
        raise NotFound("Provider not found")
    await session.refresh(row, ["models"])
    return row


async def _keeps_the_rules(session: AsyncSession, change) -> None:
    """`Refused` unless the registry changed by `change` keeps the rules, or breaks only the rule it broke before."""
    before = await registry.read(session)
    after = change(before)
    try:
        check(after)
    except ProvidersRefused as refusal:
        if str(refusal) != _breach(before):
            raise Refused(str(refusal)) from None


def _breach(providers: tuple[Provider, ...]) -> str | None:
    try:
        check(providers)
    except ProvidersRefused as refusal:
        return str(refusal)
    return None


async def _hubs_using(session: AsyncSession, provider: str, uses, purpose: str | None = None) -> list[str]:
    """The names of the hubs, archived ones included, whose answering or embedding model, as stored or as the
    installation's default they follow, or whose stored passages' model `uses` accepts, of `purpose` if given."""
    providers = await registry.read(session)
    purposes: dict[Use, Purpose] = {Use.answering: "answering", Use.embedding: "embedding"}
    names = set()
    for hub in await session.scalars(select(Hub)):
        for use, of in purposes.items():
            if purpose not in (None, of):
                continue
            choice = stored_choice(hub, use)
            if choice is None:
                try:
                    found, model = default(providers, of)
                except IndexError:
                    continue
                choice = Choice(found.name, model.name)
            if uses(choice):
                names.add(hub.name)
    if purpose in (None, "embedding"):
        async with upkeep(session):
            passages = await session.execute(
                select(Hub.name, PageChunk.embedding_provider, PageChunk.embedding_model)
                .join(Hub, Hub.id == PageChunk.hub_id)
                .where(PageChunk.embedding_provider == provider)
                .distinct()
            )
            names |= {hub for hub, p, m in passages if uses(Choice(p, m))}
    return sorted(names)


def _names(hubs: list[str]) -> str:
    return ", ".join(f'"{hub}"' for hub in hubs)

