"""Rate limiting configuration using slowapi.

The general limit per network address is a wiki-wide setting (`REQUEST_LIMIT`): `with_the_request_limit` reads it at
the start of each request, before the limiter judges the request, so a change holds from the next request.
"""

from contextvars import ContextVar

from limits.strategies import MovingWindowRateLimiter
from slowapi import Limiter
from slowapi.util import get_remote_address

from course_work.models import RequestLimit
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import WikiWideSetting

# The requests one address may send a minute until a system administrator sets another number, and the bounds of
# what they set: never so few that everyone is locked out.
REQUESTS_PER_MINUTE = 100
REQUESTS_PER_MINUTE_AT_LEAST = 10
REQUESTS_PER_MINUTE_AT_MOST = 10000

REQUEST_LIMIT = WikiWideSetting(RequestLimit, {"per_minute": REQUESTS_PER_MINUTE}, EventType.request_limit_set)

# The limit in force for the request being answered, as `with_the_request_limit` read it.
_per_minute: ContextVar[int] = ContextVar("per_minute", default=REQUESTS_PER_MINUTE)


def _address_limit() -> str:
    return f"{_per_minute.get()}/minute"


limiter = Limiter(key_func=get_remote_address, default_limits=[_address_limit])

# The questions a person posted in the last 60 s, kept in the limiter's storage: a window that moves, not one fixed at
# the first question, so the time to ask again is a minute after the oldest question still counted.
questions_limiter = MovingWindowRateLimiter(limiter.limiter.storage)


async def with_the_request_limit(request, call_next):
    """A middleware, outside the limiter's: reads the limit per address in force for this request."""
    async with request.app.state.sessions() as session:
        _per_minute.set((await REQUEST_LIMIT.get(session))["per_minute"])
    return await call_next(request)
