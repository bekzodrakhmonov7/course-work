"""Rate limiting configuration using slowapi."""

from uuid import UUID

import jwt
from fastapi import Request
from limits.strategies import MovingWindowRateLimiter
from slowapi import Limiter
from slowapi.util import get_remote_address

from course_work.security import decode_access_token

limiter = Limiter(key_func=get_remote_address, default_limits=["100/minute"])

# The questions a person posted in the last 60 s, kept in the limiter's storage: a window that moves, not one fixed at
# the first question, so the time to ask again is a minute after the oldest question still counted.
questions_limiter = MovingWindowRateLimiter(limiter.limiter.storage)


def signed_in_user_id(request: Request) -> UUID | None:
    """The user whose session token the request carries, read from the token alone; None without a valid one."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    try:
        return UUID(decode_access_token(token)["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None
