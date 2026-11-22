"""The period of restoring: for how many days a deleted page can be restored, one for the whole wiki."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.models import PeriodOfRestoring, User
from course_work.security_events import EventType

# For how many days a deleted page can be restored, counted from when it was deleted,
# until a system administrator sets another period of restoring.
RESTORABLE_DAYS = 30
# The bounds of the period a system administrator sets.
RESTORABLE_DAYS_AT_LEAST = 1
RESTORABLE_DAYS_AT_MOST = 365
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
    await session.execute(
        insert(PeriodOfRestoring)
        .values(id=_ID, days=days)
        .on_conflict_do_update(index_elements=[PeriodOfRestoring.id], set_={"days": days})
    )
    await security_events.record(session, EventType.restoring_period_set, actor=by, details={"days": days})
    await session.commit()
