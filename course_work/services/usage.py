"""Usage of the assistant, derived from the question records with no counter of its own (FR-21, SR-12): a question
counts by `asked_at`, a missing token count as 0, and the records of deleted chat sessions and removed members count as
they are kept. What the daily limits count and what system administrators read, numbers and names only, never a
question or an answer."""

from collections import defaultdict
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.database import upkeep
from course_work.services.usage_limits import USAGE_LIMITS
from course_work.limits import utc_day
from course_work.models import Hub, QuestionRecord, User
from course_work.paging import in_period
from course_work.schemas import HubUsage, PersonUsage, TokensToday, Usage, UsageToday

QUESTIONS = func.count(QuestionRecord.id)
TOKENS_IN = func.coalesce(func.sum(func.coalesce(QuestionRecord.tokens_in, 0)), 0)
TOKENS_OUT = func.coalesce(func.sum(func.coalesce(QuestionRecord.tokens_out, 0)), 0)
# The tokens in and out together: what a daily limit counts.
TOKENS_USED = TOKENS_IN + TOKENS_OUT


def _today(now: datetime):
    start, next_day = utc_day(now)
    return and_(QuestionRecord.asked_at >= start, QuestionRecord.asked_at < next_day)


async def tokens_today(session: AsyncSession, now: datetime, *, asker_id: UUID | None = None, hub_id: UUID | None = None) -> int:
    """The tokens of the UTC day of `now` of the person `asker_id`, or of the hub `hub_id`. A question still running
    counts once its record is written."""
    of = QuestionRecord.asker_id == asker_id if asker_id is not None else QuestionRecord.hub_id == hub_id
    # A sum over records the asker may not read (Table 2): as upkeep (course_work.database).
    async with upkeep(session):
        return await session.scalar(select(TOKENS_USED).where(_today(now), of))


async def usage(session: AsyncSession, now: datetime, from_: datetime | None, to: datetime | None) -> Usage:
    """The usage of the period, from inclusive, to exclusive; every record kept when neither is given. Every hub is
    listed, by name, one without questions with 0; a person only once they asked, by name, each with their hubs.
    Sums over every hub's records, for a system administrator who is a member of none: as upkeep."""
    # Read on the session's own account: upkeep does not read the wiki-wide settings.
    limits = await USAGE_LIMITS.get(session)
    async with upkeep(session):
        return await _usage(session, now, from_, to, limits)


async def _usage(
    session: AsyncSession, now: datetime, from_: datetime | None, to: datetime | None, limits: dict
) -> Usage:
    in_the_period = in_period(QuestionRecord.asked_at, from_, to)
    hubs = await session.execute(
        select(Hub.id, Hub.name, QUESTIONS, TOKENS_IN, TOKENS_OUT)
        .outerjoin(QuestionRecord, and_(QuestionRecord.hub_id == Hub.id, *in_the_period))
        .group_by(Hub.id)
        .order_by(Hub.name, Hub.id)
    )
    per_person_and_hub = await session.execute(
        select(User.id, User.display_name, User.email, Hub.id, Hub.name, QUESTIONS, TOKENS_IN, TOKENS_OUT)
        .select_from(QuestionRecord)
        .join(User, User.id == QuestionRecord.asker_id)
        .join(Hub, Hub.id == QuestionRecord.hub_id)
        .where(*in_the_period)
        .group_by(User.id, Hub.id)
        .order_by(User.display_name, User.id, Hub.name, Hub.id)
    )

    people: dict[UUID, PersonUsage] = {}
    per_hub: dict[UUID, list[HubUsage]] = defaultdict(list)
    for user_id, name, email, hub_id, hub_name, n, t_in, t_out in per_person_and_hub:
        person = people.setdefault(
            user_id, PersonUsage(user_id=user_id, name=name, email=email, questions=0, tokens_in=0, tokens_out=0)
        )
        person.questions += n
        person.tokens_in += t_in
        person.tokens_out += t_out
        per_hub[user_id].append(HubUsage(hub_id=hub_id, name=hub_name, questions=n, tokens_in=t_in, tokens_out=t_out))
    for user_id, person in people.items():
        person.per_hub = per_hub[user_id]

    return Usage(
        hubs=[
            HubUsage(hub_id=hub_id, name=name, questions=n, tokens_in=t_in, tokens_out=t_out)
            for hub_id, name, n, t_in, t_out in hubs
        ],
        people=list(people.values()),
        today=await _usage_today(session, now, limits),
    )


async def _usage_today(session: AsyncSession, now: datetime, limits: dict) -> UsageToday:
    """Today's tokens (UTC) of every hub and of every person who asked today, most used first, as the daily limits
    count them."""
    hubs = await session.execute(
        select(Hub.id, Hub.name, TOKENS_USED)
        .outerjoin(QuestionRecord, and_(QuestionRecord.hub_id == Hub.id, _today(now)))
        .group_by(Hub.id)
        .order_by(TOKENS_USED.desc(), Hub.name, Hub.id)
    )
    people = await session.execute(
        select(User.id, User.display_name, User.email, TOKENS_USED)
        .join(QuestionRecord, QuestionRecord.asker_id == User.id)
        .where(_today(now))
        .group_by(User.id)
        .order_by(TOKENS_USED.desc(), User.display_name, User.id)
    )
    return UsageToday(
        user_daily_tokens=limits["user_daily_tokens"],
        hub_daily_tokens=limits["hub_daily_tokens"],
        resets_at=utc_day(now)[1],
        hubs=[TokensToday(id=hub_id, name=name, tokens=tokens) for hub_id, name, tokens in hubs],
        people=[TokensToday(id=user_id, name=name, email=email, tokens=tokens) for user_id, name, email, tokens in people],
    )
