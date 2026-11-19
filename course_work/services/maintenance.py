"""Hubs under maintenance: a hub is under maintenance while a current version of it is left with passages by another
model than the hub's embedding model (GLOSSARY "Hub under maintenance", docs/adr/0014).

Nothing is stored of it: it begins when the hub's embedding model changes and rebuild work is written for its current
versions (`indexing.write_rebuild_work`), and ends on its own once the worker has rebuilt the last of them; a version
whose rebuild fails for good loses the passages of the other model (`SearchIndex.make_current`) and reads failed. A hub
with no passages is never under maintenance.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, distinct, false, func, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import (
    Attachment,
    AttachmentVersion,
    Hub,
    IndexingWork,
    Page,
    PageChunk,
    PageVersion,
    WorkState,
)
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import default
from course_work.services.indexing import write_rebuild_work

# The key of the advisory lock `rebuild_hubs_under_maintenance` holds while it writes.
_REBUILD_AT_START = 7_000_701


@dataclass(frozen=True)
class Maintenance:
    """How far the rebuild of a hub under maintenance has come, in current versions that have passages.

    rebuilt  those whose passages are by the hub's embedding model
    left     those whose passages are by another model
    """

    rebuilt: int
    left: int


async def under_maintenance(
    session: AsyncSession, model_giver: ModelGiver, hub_ids: list[UUID] | None = None
) -> dict[UUID, Maintenance]:
    """The hubs under maintenance, among `hub_ids` or of the whole wiki, by id, with how far each has come."""
    provider, model = default(model_giver.providers, "embedding")
    by_the_hubs_model = func.coalesce(
        and_(
            PageChunk.embedding_provider == func.coalesce(Hub.embedding_provider, provider.name),
            PageChunk.embedding_model == func.coalesce(Hub.embedding_model, model.name),
        ),
        false(),
    )
    # A page's own passages are of its current version, an attachment's of its own.
    version = func.coalesce(PageChunk.attachment_id, PageChunk.page_id)
    query = (
        select(
            PageChunk.hub_id,
            func.count(distinct(version)).filter(by_the_hubs_model),
            func.count(distinct(version)).filter(not_(by_the_hubs_model)),
        )
        .join(Hub, Hub.id == PageChunk.hub_id)
        .where(
            PageChunk.page_version_id.in_(select(Page.current_version_id))
            | PageChunk.attachment_version_id.in_(select(Attachment.current_version_id))
        )
        .group_by(PageChunk.hub_id)
    )
    if hub_ids is not None:
        query = query.where(PageChunk.hub_id.in_(hub_ids))
    return {
        hub_id: Maintenance(rebuilt=rebuilt, left=left)
        for hub_id, rebuilt, left in await session.execute(query)
        if left
    }


async def rebuild_hubs_under_maintenance(session: AsyncSession, model_giver: ModelGiver, now: datetime) -> list[UUID]:
    """Write rebuild work for every hub under maintenance that has none waiting; the hubs, by id. Committed by the
    caller.

    The worker does it when it starts: after the migration that gave every hub the installation's defaults, the
    passages were made by the model the installation used before, or record none, and this begins their rebuild with
    no one acting. A later start finds nothing to do for a hub whose rebuild waits or is done.
    """
    # Workers starting together write the work once: the second reads what the first committed.
    await session.execute(select(func.pg_advisory_xact_lock(_REBUILD_AT_START)))
    rebuilding = (
        select(Page.hub_id)
        .select_from(IndexingWork)
        .outerjoin(PageVersion, PageVersion.id == IndexingWork.page_version_id)
        .outerjoin(AttachmentVersion, AttachmentVersion.id == IndexingWork.attachment_version_id)
        .outerjoin(Attachment, Attachment.id == AttachmentVersion.attachment_id)
        .join(Page, Page.id == func.coalesce(PageVersion.page_id, Attachment.page_id))
        .where(IndexingWork.rebuild.is_(True), IndexingWork.state.in_((WorkState.queued, WorkState.indexing)))
    )
    waiting = set(await session.scalars(rebuilding))
    hub_ids = [hub_id for hub_id in await under_maintenance(session, model_giver) if hub_id not in waiting]
    for hub_id in hub_ids:
        await write_rebuild_work(session, now, hub_id)
    return hub_ids
