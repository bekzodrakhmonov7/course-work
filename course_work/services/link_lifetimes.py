"""How long an emailed link works: one lifetime for invitation links and one for reset links, for the whole wiki.

A link is given its expiry when it is sent, so a change holds for links sent after it.
"""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.models import LinkLifetimes as LinkLifetimesRow
from course_work.models import User
from course_work.security_events import EventType

# The lifetimes in force until a system administrator sets others.
INVITATION_HOURS = 72
RESET_LINK_HOURS = 1
# The bounds of what a system administrator sets, in whole hours.
INVITATION_HOURS_AT_LEAST = 1
INVITATION_HOURS_AT_MOST = 720
RESET_LINK_HOURS_AT_LEAST = 1
RESET_LINK_HOURS_AT_MOST = 24
_ID = 1


@dataclass(frozen=True)
class LinkLifetimes:
    invitation_hours: int
    reset_link_hours: int

    @property
    def invitation(self) -> timedelta:
        return timedelta(hours=self.invitation_hours)

    @property
    def reset_link(self) -> timedelta:
        return timedelta(hours=self.reset_link_hours)


async def link_lifetimes(session: AsyncSession) -> LinkLifetimes:
    """The lifetimes in force: what a system administrator set, or `INVITATION_HOURS` and `RESET_LINK_HOURS` until one
    does."""
    row = await session.scalar(select(LinkLifetimesRow).where(LinkLifetimesRow.id == _ID))
    if row is None:
        return LinkLifetimes(INVITATION_HOURS, RESET_LINK_HOURS)
    return LinkLifetimes(row.invitation_hours, row.reset_link_hours)


async def set_link_lifetimes(session: AsyncSession, lifetimes: LinkLifetimes, *, by: User) -> None:
    """Set the lifetimes for links sent from now on. Commits.

    A link already sent keeps the expiry it was given. The caller has checked
    that `by` is a system administrator and that both are within their bounds.
    """
    hours = {"invitation_hours": lifetimes.invitation_hours, "reset_link_hours": lifetimes.reset_link_hours}
    await session.execute(
        insert(LinkLifetimesRow)
        .values(id=_ID, **hours)
        .on_conflict_do_update(index_elements=[LinkLifetimesRow.id], set_=hours)
    )
    await security_events.record(session, EventType.link_lifetimes_set, actor=by, details=hours)
    await session.commit()
