"""Usage, for system administrators (FR-21): per hub and per person, how many questions were asked and how many tokens
went in and out over a period. Derived from the question records, with no counter of its own: a question counts by
`asked_at`, a missing token count as 0, and the records of deleted chat sessions and removed members count as they
are kept. Numbers and names only, never a question or an answer."""

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.config import get_settings
from course_work.deps import get_db, get_now, require_admin
from course_work.limits import TOKENS_USED, utc_day
from course_work.models import Hub, QuestionRecord, User
from course_work.schemas import HubUsage, PersonUsage, TokensToday, Usage, UsageToday

router = APIRouter(prefix="/admin/usage", tags=["usage"])


@router.get("", response_model=Usage)
async def read_usage(
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
) -> Usage:
    """The usage of the period, from inclusive, to exclusive; every record kept when neither is given. Every hub is
    listed, by name, one without questions with 0; a person only once they asked, by name, each with their hubs."""
    in_period = []
    if from_ is not None:
        in_period.append(QuestionRecord.asked_at >= from_)
    if to is not None:
        in_period.append(QuestionRecord.asked_at < to)
    questions = func.count(QuestionRecord.id)
    tokens_in = func.coalesce(func.sum(QuestionRecord.tokens_in), 0)
    tokens_out = func.coalesce(func.sum(QuestionRecord.tokens_out), 0)

    hubs = await session.execute(
        select(Hub.id, Hub.name, questions, tokens_in, tokens_out)
        .outerjoin(QuestionRecord, and_(QuestionRecord.hub_id == Hub.id, *in_period))
        .group_by(Hub.id)
        .order_by(Hub.name, Hub.id)
    )
    per_person_and_hub = await session.execute(
        select(User.id, User.full_name, User.email, Hub.id, Hub.name, questions, tokens_in, tokens_out)
        .select_from(QuestionRecord)
        .join(User, User.id == QuestionRecord.asker_id)
        .join(Hub, Hub.id == QuestionRecord.hub_id)
        .where(*in_period)
        .group_by(User.id, Hub.id)
        .order_by(func.coalesce(User.full_name, User.email), User.id, Hub.name, Hub.id)
    )

    people: dict[UUID, PersonUsage] = {}
    per_hub: dict[UUID, list[HubUsage]] = defaultdict(list)
    for user_id, full_name, email, hub_id, hub_name, n, t_in, t_out in per_person_and_hub:
        person = people.setdefault(
            user_id,
            PersonUsage(user_id=user_id, name=full_name or email, email=email, questions=0, tokens_in=0, tokens_out=0),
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
        today=await _today(session, now()),
    )


async def _today(session: AsyncSession, now: datetime) -> UsageToday:
    """Today's tokens (UTC) of every hub and of every person who asked today, most used first, as the daily limits
    count them."""
    start, next_day = utc_day(now)
    today = and_(QuestionRecord.asked_at >= start, QuestionRecord.asked_at < next_day)
    hubs = await session.execute(
        select(Hub.id, Hub.name, TOKENS_USED)
        .outerjoin(QuestionRecord, and_(QuestionRecord.hub_id == Hub.id, today))
        .group_by(Hub.id)
        .order_by(TOKENS_USED.desc(), Hub.name, Hub.id)
    )
    people = await session.execute(
        select(User.id, User.full_name, User.email, TOKENS_USED)
        .join(QuestionRecord, QuestionRecord.asker_id == User.id)
        .where(today)
        .group_by(User.id)
        .order_by(TOKENS_USED.desc(), func.coalesce(User.full_name, User.email), User.id)
    )
    settings = get_settings()
    return UsageToday(
        user_daily_tokens=settings.user_daily_tokens,
        hub_daily_tokens=settings.hub_daily_tokens,
        resets_at=next_day,
        hubs=[TokensToday(id=hub_id, name=name, tokens=tokens) for hub_id, name, tokens in hubs],
        people=[
            TokensToday(id=user_id, name=full_name or email, email=email, tokens=tokens)
            for user_id, full_name, email, tokens in people
        ],
    )
