"""The state of a source, worked out each time it is served and never stored (GLOSSARY "Source").

One query per list of sources, within the hub of the chat session, by the page, attachment and version identifiers
the sources carry.
"""

from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Attachment, Page
from course_work.schemas import ChatSource, ServedSource


async def served(db: AsyncSession, hub_id: UUID, sources: list[ChatSource]) -> list[ServedSource]:
    """`sources` as they are served now, in order: each marked outdated once its version is no longer the current
    version of its page or attachment."""
    page_ids = {s.page_id for s in sources}
    attachment_ids = {s.attachment_id for s in sources if s.attachment_id}
    current: dict[UUID, UUID | None] = {}
    if page_ids:
        # Each page with those of its attachments the sources name; a page or attachment not found here is not
        # current at all.
        rows = await db.execute(
            select(Page.id, Page.current_version_id, Attachment.id, Attachment.current_version_id)
            .outerjoin(Attachment, and_(Attachment.page_id == Page.id, Attachment.id.in_(attachment_ids)))
            .where(Page.hub_id == hub_id, Page.id.in_(page_ids))
        )
        for page_id, page_version_id, attachment_id, attachment_version_id in rows:
            current[page_id] = page_version_id
            if attachment_id is not None:
                current[attachment_id] = attachment_version_id

    def state(source: ChatSource) -> ServedSource:
        owner = source.attachment_id if source.source_type == "attachment" and source.attachment_id else source.page_id
        outdated = source.version_id is not None and owner in current and current[owner] != source.version_id
        return ServedSource.model_validate({**source.model_dump(), "outdated": outdated})

    return [state(s) for s in sources]
