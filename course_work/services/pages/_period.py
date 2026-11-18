"""The period of restoring: for how many days a deleted page can be restored, one for the whole wiki."""

import logging

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import RESTORABLE_DAYS, PeriodOfRestoring, User

logger = logging.getLogger(__name__)

_ID = 1


async def restorable_days(session: AsyncSession) -> int:
    """The period of restoring in force: what a system administrator set, or `RESTORABLE_DAYS` until one does."""
    days = await session.scalar(select(PeriodOfRestoring.days).where(PeriodOfRestoring.id == _ID))
    return RESTORABLE_DAYS if days is None else days


async def set_restorable_days(session: AsyncSession, days: int, *, by: User) -> None:
    """Set the period of restoring for deletions made from now on. Commits.

    A deletion already made keeps the date it was given. The caller has checked
    that `by` is a system administrator and that `days` is within its bounds.
    """
    email = by.email
    await session.execute(
        insert(PeriodOfRestoring)
        .values(id=_ID, days=days)
        .on_conflict_do_update(index_elements=[PeriodOfRestoring.id], set_={"days": days})
    )
    await session.commit()
    logger.warning("Period of restoring set to %d days by %r", days, email)
