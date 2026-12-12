"""Sessions: a browser signed in as a user, kept as a row on the server (docs/adr/0020).

The browser holds the session's token in a cookie scripts cannot read; the database keeps only its hash. A session
ends after the idle time without a request, the lifetime after it was opened whatever its use (both wiki-wide
settings, `session_times`, as in force at each check), and at once when its row is deleted: on sign-out, when the
password is changed or reset, and when the user is deactivated.
"""

import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import Response
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.models import SignInSession, User
from course_work.security import hash_link_token
from course_work.services.session_times import SessionTimes, session_times

# The cookie that carries the session's token. The `__Host-` prefix makes the browser refuse it unless it is Secure, for
# the path / and with no Domain: no other host, a sibling subdomain included, can set or shadow it.
COOKIE_NAME = "__Host-wiki_session"


def _token_hash(token: str) -> str:
    return hash_link_token(token)


class Sessions:
    """The sessions, over a database session and a clock. Each method leaves committing to the caller, but `resume`."""

    def __init__(self, session: AsyncSession, *, now: Callable[[], datetime]) -> None:
        self._session = session
        self._now = now

    async def start(self, user: User, *, for_set_up_only: bool = False) -> str:
        """Open a session of the user; the token for the browser's cookie. Expired sessions, anyone's, are swept away."""
        now = self._now()
        await self._session.execute(delete(SignInSession).where(_expired(now, await session_times(self._session))))
        token = secrets.token_urlsafe(32)
        self._session.add(
            SignInSession(
                token_hash=_token_hash(token),
                user_id=user.id,
                for_set_up_only=for_set_up_only,
                started_at=now,
                last_used_at=now,
            )
        )
        return token

    async def resume(self, token: str) -> SignInSession | None:
        """The session the token is of, marked used now and committed; None when there is none or it has expired by
        the times in force now.

        An expired session is deleted on the way.
        """
        signed_in = await self._session.get(SignInSession, _token_hash(token), with_for_update=True)
        if signed_in is None:
            return None
        now = self._now()
        if _has_expired(signed_in, now, await session_times(self._session)):
            await self._session.delete(signed_in)
            await self._session.commit()
            return None
        signed_in.last_used_at = now
        await self._session.commit()
        return signed_in

    async def lifetime(self) -> timedelta:
        """How long a session opened now lasts at most, by the times in force now."""
        return (await session_times(self._session)).lifetime

    async def end(self, token: str) -> None:
        """End the session the token is of, if there is one."""
        await self._session.execute(delete(SignInSession).where(SignInSession.token_hash == _token_hash(token)))


async def end_sessions_of(session: AsyncSession, user: User) -> None:
    """End every session of the user, in every browser. The caller commits."""
    await session.execute(delete(SignInSession).where(SignInSession.user_id == user.id))


async def user_id_of(sessions: async_sessionmaker, token: str | None, now: datetime) -> UUID | None:
    """Whose session the token is of, read alone and changing nothing; None for no token, an unknown one or one
    expired by `now`."""
    if not token:
        return None
    async with sessions() as session:
        times = await session_times(session)
        return await session.scalar(
            select(SignInSession.user_id).where(SignInSession.token_hash == _token_hash(token), ~_expired(now, times))
        )


def _has_expired(signed_in: SignInSession, now: datetime, times: SessionTimes) -> bool:
    return signed_in.last_used_at + times.idle <= now or signed_in.started_at + times.lifetime <= now


def _expired(now: datetime, times: SessionTimes):
    """The SQL condition of an expired session, as `_has_expired` judges one."""
    return or_(SignInSession.last_used_at <= now - times.idle, SignInSession.started_at <= now - times.lifetime)


def set_session_cookie(response: Response, token: str, lifetime: timedelta) -> None:
    """Give the browser the session's cookie: never readable by scripts, sent over HTTPS only, and never with a request
    another site starts. The browser drops it no later than the session's `lifetime`."""
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(lifetime.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )


def clear_session_cookie(response: Response) -> None:
    """Tell the browser to drop the session's cookie."""
    response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="strict")
