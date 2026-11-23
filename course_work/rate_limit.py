"""Rate limiting configuration using slowapi."""

from limits.strategies import MovingWindowRateLimiter
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address, default_limits=["100/minute"])

# The questions a person posted in the last 60 s, kept in the limiter's storage: a window that moves, not one fixed at
# the first question, so the time to ask again is a minute after the oldest question still counted.
questions_limiter = MovingWindowRateLimiter(limiter.limiter.storage)
