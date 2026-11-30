"""How long question records are kept: one period for the whole wiki, and the removal of records past their time
with the acknowledgments of the AI notice they no longer need."""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from course_work import security_events
from course_work.models import AiNoticeAcknowledgment, AnswerMemoryEntry, QuestionRecord, QuestionRecordsPeriod, User
from course_work.security_events import EventType

logger = logging.getLogger(__name__)

# For how many days a question record is kept, counted from when the question was asked,
# until a system administrator sets another period.
KEPT_DAYS = 365
# The bounds of the period a system administrator sets.
KEPT_DAYS_AT_LEAST = 1
KEPT_DAYS_AT_MOST = 3650
# How often the worker removes the records whose time has passed.
REMOVING_EVERY_SECONDS = 3600
_ID = 1


async def kept_days(session: AsyncSession) -> int:
    """The period in force: what a system administrator set, or `KEPT_DAYS` until one does."""
    days = await session.scalar(select(QuestionRecordsPeriod.days).where(QuestionRecordsPeriod.id == _ID))
    return KEPT_DAYS if days is None else days


async def set_kept_days(session: AsyncSession, days: int, *, by: User) -> None:
    """Set the period for records made from now on. Commits.

    A record already made keeps the time it was given. The caller has checked
    that `by` is a system administrator and that `days` is within its bounds.
    """
    await session.execute(
        insert(QuestionRecordsPeriod)
        .values(id=_ID, days=days)
        .on_conflict_do_update(index_elements=[QuestionRecordsPeriod.id], set_={"days": days})
    )
    # The AI notice's period too, which everyone acknowledges again.
    await security_events.record(session, EventType.question_records_period_set, actor=by, details={"days": days})
    await session.commit()


async def remove_past_their_time(session: AsyncSession, now: datetime) -> None:
    """Remove for good every question record of the wiki whose time has passed, archived hubs included, every answer
    remembered with one, and every acknowledgment of the AI notice no longer needed to show what a remaining record's
    asker was told. Commits.

    An acknowledgment is no longer needed once it is not its user's latest and no record of that user asked between it
    and their next acknowledgment remains. A user's latest acknowledgment stays while the account exists.
    """
    await session.execute(delete(QuestionRecord).where(QuestionRecord.kept_until <= now))
    # An answer remembered goes with the record it was made with.
    await session.execute(delete(AnswerMemoryEntry).where(AnswerMemoryEntry.kept_until <= now))
    acknowledgment = AiNoticeAcknowledgment
    later = aliased(AiNoticeAcknowledgment)
    next_acknowledged_at = (
        select(func.min(later.acknowledged_at))
        .where(
            later.user_id == acknowledgment.user_id,
            # The id settles two acknowledged at the same moment, as `ai_notice.has_acknowledged` does.
            tuple_(later.acknowledged_at, later.id) > tuple_(acknowledgment.acknowledged_at, acknowledgment.id),
        )
        .scalar_subquery()
    )
    asked_under_it = select(QuestionRecord.id).where(
        QuestionRecord.asker_id == acknowledgment.user_id,
        QuestionRecord.asked_at >= acknowledgment.acknowledged_at,
        QuestionRecord.asked_at < next_acknowledged_at,
    )
    await session.execute(delete(acknowledgment).where(next_acknowledged_at.is_not(None), ~asked_under_it.exists()))
    await session.commit()


async def keep_removing(sessions: async_sessionmaker[AsyncSession], now: Callable[[], datetime]) -> None:
    """Remove the records past their time every `REMOVING_EVERY_SECONDS`, for ever: the worker's second job."""
    while True:
        try:
            async with sessions() as session:
                await remove_past_their_time(session, now())
        except Exception:
            # The database is out of reach: tried again next time.
            logger.exception("Question records: removing those past their time failed")
        await asyncio.sleep(REMOVING_EVERY_SECONDS)
