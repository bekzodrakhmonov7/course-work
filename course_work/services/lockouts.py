"""Lockouts: sign-in closes for an email address after several failed sign-ins in a row.

The failures are counted by the address typed, whether or not a user stands
behind it, so that a lockout tells nobody who has an account (ADR-0009).
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import case, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import FailedSignIns, UnlockLink, User
from course_work.security import hash_link_token, new_link_token
from course_work.services.mail import Mailer, MailError, link_email

logger = logging.getLogger(__name__)

# This many failed sign-ins in a row, the first no longer ago than the window, start a lockout.
FAILED_SIGN_INS_FOR_A_LOCKOUT = 5
FAILED_SIGN_IN_WINDOW = timedelta(minutes=15)
LOCKOUT_LENGTH = timedelta(minutes=15)

# A user is emailed at most one unlock link in this time, and at most this many in one lockout:
# whoever presses the button for somebody's address can neither void each link nor fill the inbox.
UNLOCK_LINK_INTERVAL = timedelta(minutes=1)
UNLOCK_LINKS_PER_LOCKOUT = 3

# The page of the frontend an unlock link opens.
UNLOCK_PATH = "/unlock"

# No user's address is longer: users.email holds this many characters.
_LONGEST_ADDRESS = 320


class LockedOut(Exception):
    """Sign-in is closed for the address. The sentence is for the person and names the lockout's length."""

    def __init__(self) -> None:
        super().__init__(
            "Too many sign-in attempts. Please try again in 15 minutes, "
            "or get an email with a link to sign in sooner."
        )


class UnlockLinkNotValid(Exception):
    """The link cannot be used. One refusal for every reason, so the answer does not say which."""

    def __init__(self) -> None:
        super().__init__("This link is no longer valid.")


class Lockouts:
    """The wiki's lockouts, for one request. An address is the same whatever its letter case."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        mailer: Mailer,
        public_url: str,
        wiki_name: str,
        now: Callable[[], datetime],
        defer: Callable[..., Any],
    ):
        self._session = session
        self._mailer = mailer
        self._public_url = public_url
        self._wiki_name = wiki_name
        self._now = now
        # Runs a call once the request has been answered.
        self._defer = defer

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
        await self._session.execute(delete(UnlockLink).where(UnlockLink.expires_at <= now))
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
        """Open sign-in for the user's address and forget its failed sign-ins.

        The unlock link they were emailed, if any, stops working. The caller commits.
        """
        await self._session.execute(delete(FailedSignIns).where(FailedSignIns.email == user.email.lower()))
        await self._session.execute(delete(UnlockLink).where(UnlockLink.user_id == user.id))

    async def use_unlock_link(self, token: str) -> None:
        """End the lockout of the user the link was emailed to, with its count. The link then stops working.

        It opens sign-in and nothing more: no session, and the password stays.

        Raises `UnlockLinkNotValid` unless the token is that of the user's
        current link, the lockout it belongs to has not ended, and the user is active.
        """
        # The row is locked so that the same link used twice at once is used once.
        link = await self._session.scalar(
            select(UnlockLink).where(UnlockLink.token_hash == hash_link_token(token)).with_for_update()
        )
        if link is None or link.expires_at <= self._now():
            raise UnlockLinkNotValid()
        user = await self._session.get(User, link.user_id)
        if user is None or not user.is_active:
            raise UnlockLinkNotValid()
        await self.end_lockout_of(user)
        email = user.email
        await self._session.commit()
        logger.info("Unlock link used: sign-in is open again for %r", email)

    async def request_unlock_link(self, email: str) -> None:
        """Email the active user with this address an unlock link, if the address is locked out now.

        The link works until the lockout would have ended, and voids the one
        sent before. A user emailed a link less than a minute ago is not
        emailed another, nor is one who was emailed three in this lockout.

        Nothing tells the caller whether an email went out. All of it happens
        after the request has been answered, so the answer takes as long for
        an address that gets a link as for one that does not.
        """
        self._defer(self._email_unlock_link, email)

    async def _email_unlock_link(self, email: str) -> None:
        email, now = email.lower(), self._now()
        try:
            locked_until = await self._session.scalar(
                select(FailedSignIns.locked_until).where(FailedSignIns.email == email)
            )
            if locked_until is None or locked_until <= now:
                return
            # The row is locked so that requests arriving at once send one email.
            user = await self._session.scalar(select(User).where(User.email == email).with_for_update())
            if user is None or not user.is_active:
                return
            last = await self._session.get(UnlockLink, user.id)
            emails_in_lockout = 1
            if last is not None:
                if last.sent_at > now - UNLOCK_LINK_INTERVAL:
                    # They were emailed a link a moment ago, and it stays the one that works.
                    return
                # A link that ends when this lockout does was sent in this lockout.
                if last.expires_at == locked_until:
                    emails_in_lockout = last.emails_in_lockout + 1
            if emails_in_lockout > UNLOCK_LINKS_PER_LOCKOUT:
                return
            token = new_link_token()
            current_link = {
                "token_hash": hash_link_token(token),
                "expires_at": locked_until,
                "sent_at": now,
                "emails_in_lockout": emails_in_lockout,
            }
            # A user has one unlock link at a time: a new email replaces it.
            await self._session.execute(
                insert(UnlockLink)
                .values(user_id=user.id, **current_link)
                .on_conflict_do_update(index_elements=[UnlockLink.user_id], set_=current_link)
            )
            to = user.email
            await self._session.commit()
        finally:
            # The request is over: whether or not it has closed its session by now, nothing stays open here.
            await self._session.close()

        message = link_email(
            to=to,
            subject=f"Sign in to {self._wiki_name} again",
            opening=(
                f"There were several failed sign-in attempts for this address at {self._wiki_name}, "
                "so signing in with it is paused for a short while."
            ),
            purpose="sign in again without waiting",
            link_label="Sign in again without waiting",
            closing="If it was not you who tried to sign in, set a new password once you have signed in.",
            public_url=self._public_url,
            path=UNLOCK_PATH,
            token=token,
            expires_at=locked_until,
        )
        try:
            await self._mailer.send(message)
        except MailError:
            # The person was already answered, and the answer never says whether
            # an email went out. They can ask again.
            logger.exception("An unlock email could not be sent")
