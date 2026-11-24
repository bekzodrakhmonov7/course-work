"""Usage, for system administrators (FR-21): per hub and per person, how many questions were asked and how many tokens
went in and out over a period, and today's against the daily limits. Numbers and names only, never a question or an
answer. Each reading is a security event (SR-13)."""

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.deps import get_db, get_now, require_admin
from course_work.models import User
from course_work.schemas import Usage
from course_work.security_events import EventType
from course_work.services.usage import usage

router = APIRouter(prefix="/admin/usage", tags=["usage"])


@router.get("", response_model=Usage)
async def read_usage(
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
) -> Usage:
    """The usage of the period, from inclusive, to exclusive; every record kept when neither is given."""
    found = await usage(session, now(), from_, to)
    await security_events.record(session, EventType.usage_viewed, actor=user, details={"from": from_, "to": to})
    await session.commit()
    return found
