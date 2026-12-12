"""Lockouts: sign-in closes for an email address after several failed sign-ins in a row.

The failures are counted by the address typed, whether or not a user stands
behind it, so that a lockout tells nobody who has an account (ADR-0009).
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.models import FailedSignIns, LockoutSettings, UnlockLink, User
from course_work.security_events import EventType, ObjectType, Outcome, SignInFailure
from course_work.services.email_links import (
    LinkNotValid,
    active_user_to_email,
    redeem,
    send_or_log,
    sent_recently,
    store_link,
)
from course_work.services.mail import Mailer, link_email
from course_work.services.wiki_wide_settings import WikiWideSetting

# Until a system administrator sets others: this many failed sign-ins in a row, the first no longer ago than the
# window, start a lockout of this length.
FAILED_SIGN_INS_FOR_A_LOCKOUT = 5
FAILED_SIGN_IN_WINDOW_MINUTES = 15
LOCKOUT_MINUTES = 15
# A user is emailed at most this many unlock links in one lockout, and not more often than the link interval (an
# email link): whoever presses the button for somebody's address can neither void each link nor fill the inbox.
UNLOCK_LINKS_PER_LOCKOUT = 3
# The bounds of what a system administrator sets. The count is never so high that a lockout is as good as off.
FAILED_SIGN_INS_AT_LEAST = 3
FAILED_SIGN_INS_AT_MOST = 20
MINUTES_AT_LEAST = 1
MINUTES_AT_MOST = 1440
UNLOCK_LINKS_AT_LEAST = 1
UNLOCK_LINKS_AT_MOST = 10

LOCKOUT = WikiWideSetting(
    LockoutSettings,
    {
        "failed_sign_ins": FAILED_SIGN_INS_FOR_A_LOCKOUT,
        "window_minutes": FAILED_SIGN_IN_WINDOW_MINUTES,
        "lockout_minutes": LOCKOUT_MINUTES,
        "unlock_links_per_lockout": UNLOCK_LINKS_PER_LOCKOUT,
    },
    EventType.lockout_set,
)

# The page of the frontend an unlock link opens.
UNLOCK_PATH = "/unlock"

# No user's address is longer, and a longer one cannot be kept.
_LONGEST_ADDRESS = FailedSignIns.email.type.length


class LockedOut(Exception):
    """Sign-in is closed for the address. The sentence is for the person and names the lockout's length in force."""

    def __init__(self, minutes: int) -> None:
        super().__init__(
            f"Too many sign-in attempts. Please try again in {minutes} minutes, "
            "or get an email with a link to sign in sooner."
        )


class UnlockLinkNotValid(LinkNotValid):
    message = "This link is no longer valid."


class Lockouts:
    """The wiki's lockouts, for one request. An address is the same whatever its letter case.

    An attempt to sign in asks `is_locked_out`, judges the password and records
    the outcome with one of the two `record_*`, which commit: they end the
    attempt. `end_lockout_of` is a part of its caller's change, and the caller commits.
    """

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

    async def locked_out(self) -> LockedOut:
        """The refusal of a sign-in during a lockout, naming the lockout length in force."""
        return LockedOut((await LOCKOUT.get(self._session))["lockout_minutes"])

    async def is_locked_out(self, *, email: str) -> bool:
        """Whether sign-in is closed for the address now.

        Whoever asks holds the address until their transaction ends, and the
        next to ask waits: attempts arriving at once are judged one after
        another, so no sixth password is tested beside the fifth failure, and a
        right one cannot clear a lockout that started while it was being checked.
        """
        email = email.lower()
        await self._session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(email, 0))))
        locked_until = await self._session.scalar(
            select(FailedSignIns.locked_until).where(FailedSignIns.email == email)
        )
        return locked_until is not None and locked_until > self._now()

    async def record_failed_sign_in(
        self, *, email: str, user: User | None, reason: SignInFailure, in_session: bool = False
    ) -> None:
        """Count a failed sign-in for the address; the one in a row that reaches the count in force, inside the
        window in force, starts a lockout.

        During a lockout nothing changes: attempts do not extend it. Records
        that no longer matter, of any address, are removed on the way. The
        failure is a security event of `user`, or of the address as typed when
        it is nobody's, and so is the start of a lockout. Commits.
        """
        await self._record_failure(email, user, reason, in_session)
        given, email, now = email, email.lower(), self._now()
        if len(email) > _LONGEST_ADDRESS:
            # It is nobody's address, and there is nowhere to keep it.
            await self._session.commit()
            return
        lockout = await LOCKOUT.get(self._session)
        count, window = lockout["failed_sign_ins"], timedelta(minutes=lockout["window_minutes"])
        await self._session.execute(
            delete(FailedSignIns).where(
                FailedSignIns.first_failed_at <= now - window,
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
                    "locked_until": case((failures >= count, now + timedelta(minutes=lockout["lockout_minutes"]))),
                },
                where=FailedSignIns.locked_until.is_(None),
            )
            .returning(FailedSignIns.locked_until)
        )
        if started_lockout_until is not None:
            await security_events.record(
                self._session,
                EventType.lockout_started,
                actor=user,
                actor_email=given,
                target=user and (ObjectType.user, user.id),
                outcome=Outcome.refused,
                details={"failed_sign_ins": count, "locked_until": started_lockout_until},
            )
        await self._session.commit()

    async def record_refused_sign_in(self, *, email: str, user: User | None = None, in_session: bool = False) -> None:
        """Record, as a security event, that sign-in, or proving who one is inside a session, was refused because the
        address is locked out. It is not counted. Commits."""
        await self._record_failure(email, user, SignInFailure.locked_out, in_session)
        await self._session.commit()

    async def _record_failure(self, email: str, user: User | None, reason: SignInFailure, in_session: bool) -> None:
        await security_events.record(
            self._session,
            EventType.sign_in_failed,
            actor=user,
            actor_email=email[:_LONGEST_ADDRESS],
            target=user and (ObjectType.user, user.id),
            outcome=Outcome.refused if reason is SignInFailure.locked_out else Outcome.failure,
            details={"reason": reason, "in_session": in_session},
        )

    async def record_successful_sign_in(
        self, *, user: User, recovery_code: bool = False, remembered_browser: bool = False
    ) -> None:
        """Forget the failed sign-ins of the user's address: the next failure is the first again. The sign-in is a
        security event, saying whether a recovery code or a remembered browser stood in for a code. Commits."""
        await security_events.record(
            self._session,
            EventType.sign_in_succeeded,
            actor=user,
            target=(ObjectType.user, user.id),
            details={"recovery_code": recovery_code, "remembered_browser": remembered_browser},
        )
        await self._forget_failed_sign_ins(user.email)
        await self._session.commit()

    async def _forget_failed_sign_ins(self, email: str) -> None:
        await self._session.execute(delete(FailedSignIns).where(FailedSignIns.email == email.lower()))

    async def end_lockout_of(self, user: User) -> None:
        """Open sign-in for the user's address and forget its failed sign-ins.

        The unlock link they were emailed, if any, stops working. The caller commits.
        """
        await self._forget_failed_sign_ins(user.email)
        await self._session.execute(delete(UnlockLink).where(UnlockLink.user_id == user.id))

    async def use_unlock_link(self, *, token: str) -> None:
        """End the lockout of the user the link was emailed to, with its count. The link then stops working.

        It opens sign-in and nothing more: no session, and the password stays.

        Raises `UnlockLinkNotValid` unless the token is that of the user's
        current link, the lockout it belongs to has not ended, and the user is active.
        """
        _, user = await redeem(self._session, UnlockLink, token, self._now(), UnlockLinkNotValid)
        await self.end_lockout_of(user)
        await security_events.record(self._session, EventType.unlock_link_used, actor=user, target=(ObjectType.user, user.id))
        await self._session.commit()

    async def request_unlock_link(self, *, email: str) -> None:
        """Email the active user with this address an unlock link, if the address is locked out now.

        The link works until the lockout would have ended, and voids the one
        sent before. A user emailed a link within the link interval is not
        emailed another, nor is one emailed as many as one lockout allows.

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
            user = await active_user_to_email(self._session, email)
            if user is None:
                return
            last = await self._session.get(UnlockLink, user.id)
            if await sent_recently(self._session, last, now):
                return
            # A link that ends when this lockout does was sent in this lockout.
            emails_in_lockout = 1
            if last is not None and last.expires_at == locked_until:
                emails_in_lockout = last.emails_in_lockout + 1
            if emails_in_lockout > (await LOCKOUT.get(self._session))["unlock_links_per_lockout"]:
                return
            token = await store_link(
                self._session,
                UnlockLink,
                user.id,
                expires_at=locked_until,
                sent_at=now,
                emails_in_lockout=emails_in_lockout,
            )
            await security_events.record(
                self._session, EventType.unlock_link_sent, actor=user, target=(ObjectType.user, user.id)
            )
            to = user.email
            await self._session.commit()
        finally:
            # The request is over: whether or not it has closed its session by now, nothing stays open here.
            await self._session.close()

        message = link_email(
            to=to,
            subject=f"Too many sign-in attempts at {self._wiki_name}",
            opening=(
                f"There were several failed sign-in attempts for this address at {self._wiki_name}, "
                "so sign-in is closed for it for a short while."
            ),
            purpose="end the wait and sign in with your password as usual",
            # The link signs nobody in: it only opens sign-in again.
            link_label="End the wait",
            after_link_label=" and sign in with your password as usual",
            closing="If it was not you who tried to sign in, set a new password once you have signed in.",
            public_url=self._public_url,
            path=UNLOCK_PATH,
            token=token,
            expires_at=locked_until,
        )
        await send_or_log(self._mailer, message, "An unlock email")
