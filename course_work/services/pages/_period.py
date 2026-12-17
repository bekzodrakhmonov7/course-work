"""The period of restoring: for how many days a deleted page can be restored, one for the whole wiki."""

from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import User
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import WikiWideSetting

# For how many days a deleted page can be restored, counted from when it was deleted,
# until a system administrator sets another period of restoring.
RESTORABLE_DAYS = 30
# The bounds of the period a system administrator sets.
RESTORABLE_DAYS_AT_LEAST = 1
RESTORABLE_DAYS_AT_MOST = 365

RESTORING = WikiWideSetting(
    "period_of_restoring", {"days": RESTORABLE_DAYS}, EventType.restoring_period_set, prefix="restoring_"
)


async def restorable_days(session: AsyncSession) -> int:
    """The period of restoring in force: what a system administrator set, or `RESTORABLE_DAYS` until one does."""
    return (await RESTORING.get(session))["days"]


async def set_restorable_days(session: AsyncSession, days: int, *, by: User) -> None:
    """Set the period of restoring for deletions made from now on. Commits.

    A deletion already made keeps the date it was given. The caller has checked
    that `by` is a system administrator and that `days` is within its bounds.
    """
    await RESTORING.set(session, {"days": days}, by=by)
