"""The questions of a hub that ended "not found", for its hub administrators."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_db, get_hub_access
from course_work.hub_access import HubAccess
from course_work.models import QuestionEnd, QuestionRecord
from course_work.schemas import NotFoundQuestion

router = APIRouter(prefix="/hubs/{hub_id}/not-found-questions", tags=["not found questions"])


@router.get("", response_model=list[NotFoundQuestion])
async def list_not_found_questions(
    hub_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
    session: AsyncSession = Depends(get_db),
) -> list[QuestionRecord]:
    """The hub's question records that ended "not found", newest first, each asked question its own line; archived
    hub or not. Read only."""
    await hub_access.administer(hub_id)
    return list(
        await session.scalars(
            select(QuestionRecord)
            .where(QuestionRecord.hub_id == hub_id, QuestionRecord.end == QuestionEnd.not_found)
            .order_by(QuestionRecord.asked_at.desc())
        )
    )
