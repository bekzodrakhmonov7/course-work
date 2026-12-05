"""A wiki-wide setting: a value for the whole wiki, kept in a table of one row, that a system administrator sets.

Until one is set, the setting is its default. Setting it is recorded as a security event.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.models import Base, User
from course_work.security_events import EventType

_ID = 1


@dataclass(frozen=True)
class WikiWideSetting:
    """One setting: its table, the default of each of its columns, and the security event that records a change."""

    model: type[Base]
    defaults: dict[str, int]
    event_type: EventType

    async def get(self, session: AsyncSession) -> dict[str, int]:
        """The values in force: what a system administrator set, or the defaults until one does."""
        row = (
            await session.execute(
                select(*(getattr(self.model, name) for name in self.defaults)).where(self.model.id == _ID)
            )
        ).first()
        return dict(self.defaults) if row is None else dict(row._mapping)

    async def set(self, session: AsyncSession, values: dict[str, int], *, by: User) -> None:
        """Set the values and record the change as done by `by`. Commits.

        The caller has checked that `by` is a system administrator and that the values are within their bounds.
        """
        await session.execute(
            insert(self.model)
            .values(id=_ID, **values)
            .on_conflict_do_update(index_elements=[self.model.id], set_=values)
        )
        await security_events.record(session, self.event_type, actor=by, details=values)
        await session.commit()
