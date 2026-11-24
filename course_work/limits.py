"""Limits that say why and until when (SR-12): every refusal by a limit has one shape.

HTTP 429 (a question too long: 422) with `{"detail": sentence, "code": the limit, "retry_at": ISO-8601 UTC or null}`,
the numbers its sentence names as fields of their own, and, when there is a time to try again, a `Retry-After` header
in seconds. The sentence names the time in UTC, and the day when it is not today's; a client puts in the person's local
time from `retry_at` and the numbers from their fields.
"""

import enum
import math
from datetime import UTC, datetime, time, timedelta

from fastapi.responses import JSONResponse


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
    # How many versions of one hub may wait to be indexed; there is no time to try again, only once some are indexed.
    indexing_queue = "indexing_queue"


# The sentence of each refusal: `{time}` is when to try again, the rest the numbers the refusal is given.
SENTENCES = {
    Limit.address_rate: "Too many requests from your network. Try again at {time}.",
    Limit.question_length: "A question can be at most {longest:,} characters long. This one is {length:,}.",
    Limit.question_rate: "You have asked {questions} questions in the last minute. You can ask again at {time}.",
    Limit.user_daily_tokens: "You have used today's allowance of the assistant. You can ask again at {time}.",
    Limit.hub_daily_tokens: "This hub has used today's allowance of the assistant. You can ask again at {time}.",
    Limit.indexing_queue: (
        "This hub has {waiting:,} versions waiting to be indexed, and may have at most {most:,}. "
        "Try again once some have been indexed."
    ),
}


def refusal(limit: Limit, *, retry_at: datetime | None = None, now: datetime | None = None, **numbers: int) -> JSONResponse:
    """The refusal by `limit`, to try again at `retry_at` as of `now`; none is given for a question too long, which no
    time makes fit, nor for a hub's indexing work, whose end no one knows. `numbers` are those the limit's sentence names."""
    content = {"code": limit.value, "retry_at": None, **numbers}
    headers = {}
    when = None
    if retry_at is not None:
        retry_at, now = retry_at.astimezone(UTC), now.astimezone(UTC)
        when = f"{retry_at:%H:%M} UTC" + (" tomorrow" if retry_at.date() > now.date() else "")
        content["retry_at"] = retry_at.isoformat().replace("+00:00", "Z")
        headers["Retry-After"] = str(max(1, math.ceil((retry_at - now).total_seconds())))
    return JSONResponse(
        status_code=422 if limit is Limit.question_length else 429,
        content={"detail": SENTENCES[limit].format(time=when, **numbers), **content},
        headers=headers,
    )
