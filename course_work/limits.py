"""Limits that say why and until when (SR-12): every refusal by a limit has one shape.

HTTP 429 with `{"detail": sentence, "code": the limit, "retry_at": ISO-8601 UTC or null}` and a `Retry-After` header in
seconds. The sentence names the time in UTC; a client puts in the person's local time from `retry_at`.
"""

import enum
import math
from datetime import UTC, datetime

from fastapi.responses import JSONResponse


class Limit(str, enum.Enum):
    """The limits the wiki refuses by, each the `code` of its refusal."""

    # The general limit per network address, on every route.
    address_rate = "address_rate"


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
