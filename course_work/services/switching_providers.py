"""A system administrator switches a cloud provider off and on (FR-17, docs/adr/0014).

A provider is switched off while `switched_off_providers` holds a row of it; the module that gives a model reads that
at every call (`model_giver.switched_off`). Switching off gives every hub that answers, scans or is indexed by the
provider the installation's default in the same act, the last putting the hub under maintenance; switching on changes
no hub.
"""

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Hub, SwitchedOffProvider, User
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import Provider, default
from course_work.services.indexing import write_rebuild_work


async def hubs_by_provider(session: AsyncSession, model_giver: ModelGiver) -> dict[str, dict[Use, int]]:
    """For each registered provider by name, how many hubs answer by it, scan by it and are indexed by it."""
    counts = {provider.name: dict.fromkeys(Use, 0) for provider in model_giver.providers}
    for hub in await session.scalars(select(Hub)):
        for use in Use:
            provider, _ = model_giver.chosen(hub, use)
            if provider in counts:
                counts[provider][use] += 1
    return counts


async def switch_off(session: AsyncSession, model_giver: ModelGiver, provider: Provider, by: User, now: datetime) -> None:
    """Switch the cloud provider `provider` off and give the hubs that use it the installation's defaults, each hub
    remembering what was replaced; a hub indexed by it goes under maintenance. Committed by the caller."""
    assert provider.location == "cloud", "the on-premises provider is never switched off"
    if await session.get(SwitchedOffProvider, provider.name) is None:
        session.add(SwitchedOffProvider(provider=provider.name, switched_off_by_id=by.id, switched_off_at=now))
        await session.flush()
    answering, answering_model = default(model_giver.providers, "answering")
    rebuilt = []
    # Locked: a hub administrator's change of a hub's models reads the switched-off providers once it holds its hub.
    for hub in await session.scalars(select(Hub).with_for_update()):
        replaced = []
        if hub.answering_provider == provider.name:
            replaced.append({"use": "answering", "provider": provider.name, "name": hub.answering_model})
            hub.answering_provider = hub.answering_model = None
        if hub.scan_provider == provider.name:
            replaced.append({"use": "scan", "provider": provider.name, "name": hub.scan_model})
            hub.scan_provider, hub.scan_model = answering.name, answering_model.name
        if hub.embedding_provider == provider.name:
            replaced.append({"use": "embedding", "provider": provider.name, "name": hub.embedding_model})
            hub.embedding_provider = hub.embedding_model = None
            rebuilt.append(hub.id)
        if replaced:
            hub.replaced_models = [*hub.replaced_models, *replaced]
    # The hubs' rows first, as a change of a hub's embedding model does (`routers.hubs.change_hub_models`).
    await session.flush()
    for hub_id in rebuilt:
        await write_rebuild_work(session, now, hub_id)


async def switch_on(session: AsyncSession, provider: Provider) -> None:
    """Switch the provider on again; no hub changes. Committed by the caller."""
    await session.execute(delete(SwitchedOffProvider).where(SwitchedOffProvider.provider == provider.name))
