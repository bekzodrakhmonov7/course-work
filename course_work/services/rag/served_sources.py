"""The state of a source, worked out each time it is served and never stored (GLOSSARY "Source").

One query per list of sources, within the hub of the chat session, by the page, attachment and version identifiers
the sources carry.
"""

from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Attachment, Page
from course_work.schemas import ChatSource, ServedSource, attachment_of


async def mark_outdated_and_gone(db: AsyncSession, hub_id: UUID, sources: list[ChatSource]) -> list[ServedSource]:
    """`sources` as they are served now, in order: each marked outdated once its version is no longer the current
    version of its page or attachment, and gone once its page is deleted or no longer exists ("page", also for an
    attachment of such a page) or its attachment no longer exists ("attachment")."""
    page_ids = {s.page_id for s in sources}
    attachment_ids = {s.attachment_id for s in sources if s.attachment_id}
    current: dict[UUID, UUID | None] = {}
    deleted_pages: set[UUID] = set()
    if page_ids:
        # Each page with those of its attachments the sources name; a page or attachment not found here is not
        # current at all.
        rows = await db.execute(
            select(Page.id, Page.current_version_id, Page.deletion_id, Attachment.id, Attachment.current_version_id)
            .outerjoin(Attachment, and_(Attachment.page_id == Page.id, Attachment.id.in_(attachment_ids)))
            .where(Page.hub_id == hub_id, Page.id.in_(page_ids))
        )
        for page_id, page_version_id, deletion_id, attachment_id, attachment_version_id in rows:
            current[page_id] = page_version_id
            if deletion_id is not None:
                deleted_pages.add(page_id)
            if attachment_id is not None:
                current[attachment_id] = attachment_version_id

    def state(source: ChatSource) -> ServedSource:
        owner = attachment_of(source.source_type, source.attachment_id) or source.page_id
        outdated = source.version_id is not None and owner in current and current[owner] != source.version_id
        if source.page_id not in current or source.page_id in deleted_pages:
            gone = "page"
        elif owner not in current:
            gone = "attachment"
        else:
            gone = None
        return ServedSource.model_validate({**source.model_dump(), "outdated": outdated, "gone": gone})

    return [state(s) for s in sources]
