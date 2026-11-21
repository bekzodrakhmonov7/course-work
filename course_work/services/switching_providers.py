"""A system administrator switches a cloud provider off and on (FR-17, docs/adr/0014).

A provider is switched off while `switched_off_providers` holds a row of it; the module that gives a model reads that
at every call (`model_giver.switched_off`). Switching off gives every hub that answers by the provider the
installation's default answering model in the same act; a hub indexed by it keeps its embedding model, which nothing
changes (docs/adr/0017), and is without it while the provider is off. Switching on changes no hub.
"""

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Hub, SwitchedOffProvider, User
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelGiver, store_choice, stored_choice
from course_work.services.ai.providers import Provider


async def hubs_by_provider(session: AsyncSession, model_giver: ModelGiver) -> dict[str, dict[Use, int]]:
    """For each registered provider by name, how many hubs answer by it and how many are indexed by it."""
    counts = {provider.name: dict.fromkeys(Use, 0) for provider in model_giver.providers}
    for hub in await session.scalars(select(Hub)):
        for use in Use:
            provider, _ = model_giver.chosen(hub, use)
            if provider in counts:
                counts[provider][use] += 1
    return counts


async def switch_off(session: AsyncSession, model_giver: ModelGiver, provider: Provider, by: User, now: datetime) -> None:
    """Switch the cloud provider `provider` off and give the hubs that answer by it the installation's default
    answering model; a hub indexed by it is without its embedding model meanwhile. Committed by the caller."""
    assert provider.location == "cloud", "the on-premises provider is never switched off"
    if await session.get(SwitchedOffProvider, provider.name) is None:
        session.add(SwitchedOffProvider(provider=provider.name, switched_off_by_id=by.id, switched_off_at=now))
        await session.flush()
    # Locked: a hub administrator's change of a hub's models reads the switched-off providers once it holds its hub.
    for hub in await session.scalars(select(Hub).with_for_update()):
        stored = stored_choice(hub, Use.answering)
        if stored is not None and stored.provider == provider.name:
            store_choice(hub, Use.answering, None)


async def switch_on(session: AsyncSession, provider: Provider) -> None:
    """Switch the provider on again; no hub changes. Committed by the caller."""
    await session.execute(delete(SwitchedOffProvider).where(SwitchedOffProvider.provider == provider.name))
