"""Password resets: how a user who forgot their password sets a new one.

The user asks with their email address and the wiki emails them a single-use
link that lives one hour, or as long as a system administrator set: an email link (ADR-0006).
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.models import PasswordReset, User
from course_work.password_rule import PASSWORD_RULE, check_password
from course_work.security import hash_password
from course_work.security_events import EventType, ObjectType
from course_work.services.email_links import (
    LinkNotValid,
    active_user_to_email,
    redeem,
    send_or_log,
    sent_recently,
    store_link,
)
from course_work.services.link_lifetimes import link_lifetimes
from course_work.services.lockouts import Lockouts
from course_work.services.mail import Mailer, link_email
from course_work.services.sessions import end_sessions_of
from course_work.services.two_step_sign_in import forget_remembered_browsers

# The page of the frontend a reset link opens.
RESET_PASSWORD_PATH = "/reset-password"


class ResetLinkNotValid(LinkNotValid):
    message = "This reset link is no longer valid. Ask for a new one"


class PasswordResets:
    """The wiki's password resets, for one request."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        lockouts: Lockouts,
        mailer: Mailer,
        public_url: str,
        wiki_name: str,
        now: Callable[[], datetime],
        defer: Callable[..., Any],
    ):
        self._session = session
        self._lockouts = lockouts
        self._mailer = mailer
        self._public_url = public_url
        self._wiki_name = wiki_name
        self._now = now
        # Runs a call once the request has been answered.
        self._defer = defer

    async def request(self, *, email: str) -> None:
        """Email the active user with this address a reset link, voiding the one sent before.

        A user emailed a link less than a minute ago is not emailed another.

        Nothing tells the caller whether that happened: an unknown address and
        a deactivated user get no email and no error. All of it happens after
        the request has been answered, so the answer takes as long for an
        address that gets a link as for one that does not.
        """
        self._defer(self._email_link, email)

    async def _email_link(self, email: str) -> None:
        try:
            user = await active_user_to_email(self._session, email)
            if user is None:
                return
            sent_at = self._now()
            if await sent_recently(self._session, await self._session.get(PasswordReset, user.id), sent_at):
                return
            expires_at = sent_at + (await link_lifetimes(self._session)).reset_link
            token = await store_link(self._session, PasswordReset, user.id, sent_at=sent_at, expires_at=expires_at)
            await security_events.record(
                self._session, EventType.password_reset_link_sent, actor=user, target=(ObjectType.user, user.id)
            )
            await self._session.commit()
        finally:
            # The request is over: whether or not it has closed its session by now, nothing stays open here.
            await self._session.close()

        message = link_email(
            to=user.email,
            subject=f"Reset your password at {self._wiki_name}",
            opening=f"Someone asked to reset your password at {self._wiki_name}.",
            purpose="choose a new password",
            link_label="Choose a new password",
            closing="If you did not ask for this, you can ignore this email: your password stays as it is.",
            public_url=self._public_url,
            path=RESET_PASSWORD_PATH,
            token=token,
            expires_at=expires_at,
        )
        await send_or_log(self._mailer, message, "A password reset email")

    async def void_link_of(self, user: User) -> None:
        """Make the reset link `user` was emailed, if any, stop working. The caller commits."""
        await self._session.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))

    async def reset(self, *, token: str, password: str) -> None:
        """Set the password of the user the link was sent to. The link then stops working.

        A lockout of the user's address ends with it: they proved the mailbox is theirs.
        Their remembered browsers are forgotten and every session of theirs ends: a reset is a sign that
        something leaked.

        Raises `ResetLinkNotValid` unless the token is that of the user's
        current, unexpired link and the user is active, and `PasswordRefused`
        when the password may not be set; the link then still works.
        """
        password_reset, user = await redeem(self._session, PasswordReset, token, self._now(), ResetLinkNotValid)

        check_password(password, email=user.email, name=user.full_name, **await PASSWORD_RULE.get(self._session))

        user.password_hash = hash_password(password)
        await self._session.delete(password_reset)
        await self._lockouts.end_lockout_of(user)
        await forget_remembered_browsers(self._session, user)
        await end_sessions_of(self._session, user)
        await security_events.record(self._session, EventType.password_reset, actor=user, target=(ObjectType.user, user.id))
        await self._session.commit()
