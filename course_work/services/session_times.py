"""How long a session lasts: ended after an idle time without a request, and after a lifetime from sign-in however
used, for the whole wiki.

Each session is judged by the times in force at its next check, so a change holds for sessions already open.
"""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import SessionTimes as SessionTimesRow
from course_work.models import User
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import WikiWideSetting

# The times in force until a system administrator sets others.
IDLE_MINUTES = 30
LIFETIME_HOURS = 12
# The bounds of what a system administrator sets: an idle time of up to a day, a lifetime of up to 7 days.
IDLE_MINUTES_AT_LEAST = 1
IDLE_MINUTES_AT_MOST = 1440
LIFETIME_HOURS_AT_LEAST = 1
LIFETIME_HOURS_AT_MOST = 168

SESSION_TIMES = WikiWideSetting(
    SessionTimesRow,
    {"idle_minutes": IDLE_MINUTES, "lifetime_hours": LIFETIME_HOURS},
    EventType.session_times_set,
)


@dataclass(frozen=True)
class SessionTimes:
    idle_minutes: int
    lifetime_hours: int

    @property
    def idle(self) -> timedelta:
        return timedelta(minutes=self.idle_minutes)

    @property
    def lifetime(self) -> timedelta:
        return timedelta(hours=self.lifetime_hours)


async def session_times(session: AsyncSession) -> SessionTimes:
    """The times in force: what a system administrator set, or `IDLE_MINUTES` and `LIFETIME_HOURS` until one does."""
    return SessionTimes(**await SESSION_TIMES.get(session))


async def set_session_times(session: AsyncSession, times: SessionTimes, *, by: User) -> None:
    """Set the times every session is judged by from its next check on. Commits.

    The caller has checked that `by` is a system administrator and that both are within their bounds.
    """
    await SESSION_TIMES.set(session, {"idle_minutes": times.idle_minutes, "lifetime_hours": times.lifetime_hours}, by=by)
