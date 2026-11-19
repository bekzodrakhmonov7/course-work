"""Hubs under maintenance: a hub is under maintenance while a current version of it is left with passages by another
model than the hub's embedding model (GLOSSARY "Hub under maintenance", docs/adr/0014).

Nothing is stored of it: it begins when the hub's embedding model changes and rebuild work is written for its current
versions (`indexing.write_rebuild_work`), and ends on its own once the worker has rebuilt the last of them. A hub with
no passages is never under maintenance.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, distinct, false, func, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Attachment, Hub, Page, PageChunk
from course_work.services.ai.model_policy import ModelPolicy
from course_work.services.ai.providers import default


@dataclass(frozen=True)
class Maintenance:
    """How far the rebuild of a hub under maintenance has come, in current versions that have passages.

    rebuilt  those whose passages are by the hub's embedding model
    left     those whose passages are by another model
    """

    rebuilt: int
    left: int


async def under_maintenance(
    session: AsyncSession, models: ModelPolicy, hub_ids: list[UUID] | None = None
) -> dict[UUID, Maintenance]:
    """The hubs under maintenance, among `hub_ids` or of the whole wiki, by id, with how far each has come."""
    provider, model = default(models.providers, "embedding")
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
