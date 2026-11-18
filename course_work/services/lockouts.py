"""Lockouts: sign-in closes for an email address after several failed sign-ins in a row.

The failures are counted by the address typed, whether or not a user stands
behind it, so that a lockout tells nobody who has an account (ADR-0009).
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import case, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import FailedSignIns, User

logger = logging.getLogger(__name__)

# This many failed sign-ins in a row, the first no longer ago than the window, start a lockout.
FAILED_SIGN_INS_FOR_A_LOCKOUT = 5
FAILED_SIGN_IN_WINDOW = timedelta(minutes=15)
LOCKOUT_LENGTH = timedelta(minutes=15)

# No user's address is longer: users.email holds this many characters.
_LONGEST_ADDRESS = 320


class LockedOut(Exception):
    """Sign-in is closed for the address. The sentence is for the person and names the lockout's length."""

    def __init__(self) -> None:
        super().__init__(
            "Too many sign-in attempts. Please try again in 15 minutes, "
            "or get an email with a link to sign in sooner."
        )


class Lockouts:
    """The wiki's lockouts, for one request. An address is the same whatever its letter case."""

    def __init__(self, session: AsyncSession, *, now: Callable[[], datetime]):
        self._session = session
        self._now = now

    async def is_locked_out(self, email: str) -> bool:
        """Whether sign-in is closed for the address now."""
        locked_until = await self._session.scalar(
            select(FailedSignIns.locked_until).where(FailedSignIns.email == email.lower())
        )
        return locked_until is not None and locked_until > self._now()

    async def record_failed_sign_in(self, email: str) -> None:
        """Count a failed sign-in for the address; the fifth in a row inside the window starts a lockout.

        During a lockout nothing changes: attempts do not extend it. Records
        that no longer matter, of any address, are removed on the way. Commits.
        """
        email, now = email.lower(), self._now()
        if len(email) > _LONGEST_ADDRESS:
            # It is nobody's address, and there is nowhere to keep it.
            return
        await self._session.execute(
            delete(FailedSignIns).where(
                FailedSignIns.first_failed_at <= now - FAILED_SIGN_IN_WINDOW,
                or_(FailedSignIns.locked_until.is_(None), FailedSignIns.locked_until <= now),
            )
        )
        failures = FailedSignIns.failures + 1
        # One statement, so that failed sign-ins arriving at once are each counted.
        started_lockout_until = await self._session.scalar(
            insert(FailedSignIns)
            .values(email=email, failures=1, first_failed_at=now)
            .on_conflict_do_update(
                index_elements=[FailedSignIns.email],
                set_={
                    "failures": failures,
                    "locked_until": case((failures >= FAILED_SIGN_INS_FOR_A_LOCKOUT, now + LOCKOUT_LENGTH)),
                },
                where=FailedSignIns.locked_until.is_(None),
            )
            .returning(FailedSignIns.locked_until)
        )
        await self._session.commit()
        if started_lockout_until is not None:
            # %r: the address is whatever was typed, line breaks included.
            logger.warning(
                "Lockout: sign-in is closed for %r until %s after %d failed sign-ins in a row",
                email,
                started_lockout_until.isoformat(),
                FAILED_SIGN_INS_FOR_A_LOCKOUT,
            )

    async def record_successful_sign_in(self, email: str) -> None:
        """Forget the failed sign-ins of the address: the next failure is the first again. Commits."""
        await self._session.execute(delete(FailedSignIns).where(FailedSignIns.email == email.lower()))
        await self._session.commit()

    async def end_lockout_of(self, user: User) -> None:
        """Open sign-in for the user's address and forget its failed sign-ins. The caller commits."""
        await self._session.execute(delete(FailedSignIns).where(FailedSignIns.email == user.email.lower()))
