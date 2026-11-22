"""Limits that say why and until when (SR-12): every refusal by a limit has one shape.

HTTP 429 (a question too long: 422) with `{"detail": sentence, "code": the limit, "retry_at": ISO-8601 UTC or null}`
and, when there is a time to try again, a `Retry-After` header in seconds. The sentence names the time in UTC; a client
puts in the person's local time from `retry_at`.
"""

import enum
import math
from datetime import UTC, datetime, time, timedelta

from fastapi.responses import JSONResponse
from sqlalchemy import func

from course_work.models import QuestionRecord

# The tokens in and out of the question records summed, a missing count as 0: what a daily limit counts.
TOKENS_USED = func.coalesce(
    func.sum(func.coalesce(QuestionRecord.tokens_in, 0) + func.coalesce(QuestionRecord.tokens_out, 0)), 0
)


def utc_day(now: datetime) -> tuple[datetime, datetime]:
    """The UTC day of `now`: its midnight and the next, when the daily limits open again."""
    start = datetime.combine(now.astimezone(UTC).date(), time(), tzinfo=UTC)
    return start, start + timedelta(days=1)


class Limit(str, enum.Enum):
    """The limits the wiki refuses by, each the `code` of its refusal."""

    # The general limit per network address, on every route.
    address_rate = "address_rate"
    # The longest question, in characters.
    question_length = "question_length"
    # How many questions one person may post in 60 seconds, across hubs.
    question_rate = "question_rate"
    # How many tokens one person may use a UTC day, across hubs.
    user_daily_tokens = "user_daily_tokens"
    # How many tokens one hub may use a UTC day, across its members.
    hub_daily_tokens = "hub_daily_tokens"


def refusal(sentence: str, limit: Limit, retry_at: datetime, *, now: datetime) -> JSONResponse:
    """The refusal by `limit`, with `{time}` in `sentence` put in as the time of `retry_at` in UTC."""
    retry_at = retry_at.astimezone(UTC)
    return JSONResponse(
        status_code=429,
        content={
            "detail": sentence.format(time=f"{retry_at:%H:%M} UTC"),
            "code": limit.value,
            "retry_at": retry_at.isoformat().replace("+00:00", "Z"),
        },
        headers={"Retry-After": str(max(1, math.ceil((retry_at - now).total_seconds())))},
    )


def length_refusal(longest: int, length: int) -> JSONResponse:
    """The refusal of a question of `length` characters, past the `longest` a question may be; no time makes it fit."""
    return JSONResponse(
        status_code=422,
        content={
            "detail": f"A question can be at most {longest:,} characters long. This one is {length:,}.",
            "code": Limit.question_length.value,
            "retry_at": None,
        },
    )
