"""A system administrator switches a cloud provider off and on (FR-17, docs/adr/0014, docs/adr/0017).

A provider is switched off while `switched_off_providers` holds a row of it; the module that gives a model reads that
before every request, each batch of a large document's passages included, so a switched-off provider receives nothing
more from any work, work begun before included. Switching off gives every hub that answers by the provider the
installation's default answering model in the same act; a hub indexed by it keeps its embedding model, which nothing
changes, and is without it while the provider is off. Switching on changes no hub, and makes the work waiting in the
hubs indexed by the provider due at once.
"""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.database import upkeep
from course_work.models import (
    Attachment,
    AttachmentVersion,
    Hub,
    IndexingWork,
    Page,
    PageVersion,
    SwitchedOffProvider,
    User,
    WorkState,
)
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import Choice, ModelGiver, store_choice, stored_choice, stored_name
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


async def switch_off(
    session: AsyncSession, model_giver: ModelGiver, provider: Provider, by: User, now: datetime
) -> list[tuple[UUID, str]]:
    """Switch the cloud provider `provider` off and give the hubs that answer by it the installation's default
    answering model; a hub indexed by it is without its embedding model meanwhile. Returns each hub given the default
    with its answering model before, for the record of the change. Committed by the caller."""
    assert provider.location == "cloud", "the on-premises provider is never switched off"
    if await session.get(SwitchedOffProvider, provider.name) is None:
        session.add(SwitchedOffProvider(provider=provider.name, switched_off_by_id=by.id, switched_off_at=now))
        await session.flush()
    return await give_the_default(session, lambda chosen: chosen.provider == provider.name)


async def give_the_default(session: AsyncSession, replaced: Callable[[Choice], bool]) -> list[tuple[UUID, str]]:
    """Give the installation's default answering model to every hub whose answering model, chosen by name, is
    `replaced`: by switching its provider off, or at start when it is no longer in the configuration. Returns each hub
    given the default with its answering model before, for the record of the change. Committed by the caller."""
    given_the_default = []
    # Locked, in one order: a hub administrator's change of a hub's models reads the switched-off providers once it
    # holds its hub, and a second process starting meanwhile reads each hub once this one is committed, finding it
    # given the default already.
    for hub in await session.scalars(select(Hub).order_by(Hub.id).with_for_update()):
        stored = stored_choice(hub, Use.answering)
        if stored is not None and replaced(stored):
            given_the_default.append((hub.id, stored_name(hub, Use.answering)))
            store_choice(hub, Use.answering, None)
    return given_the_default


async def switch_on(session: AsyncSession, model_giver: ModelGiver, provider: Provider, now: datetime) -> None:
    """Switch the provider on again; no hub changes. The work queued in the hubs indexed by it, the passages that
    waited for their embedding model among it, is due `now`, not after its pause. Committed by the caller."""
    await session.execute(delete(SwitchedOffProvider).where(SwitchedOffProvider.provider == provider.name))
    indexed_by_it = [
        hub.id
        for hub in await session.scalars(select(Hub))
        if model_giver.chosen(hub, Use.embedding).provider == provider.name
    ]
    if not indexed_by_it:
        return
    async with upkeep(session):
        await _make_due(session, Page.hub_id.in_(indexed_by_it), now)


async def _make_due(session: AsyncSession, in_them, now: datetime) -> None:
    page_versions = select(PageVersion.id).join(Page, Page.id == PageVersion.page_id).where(in_them)
    attachment_versions = (
        select(AttachmentVersion.id)
        .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
        .join(Page, Page.id == Attachment.page_id)
        .where(in_them)
    )
    await session.execute(
        update(IndexingWork)
        .where(
            IndexingWork.state == WorkState.queued,
            IndexingWork.due_at > now,
            or_(
                IndexingWork.page_version_id.in_(page_versions),
                IndexingWork.attachment_version_id.in_(attachment_versions),
            ),
        )
        .values(due_at=now)
    )
