"""Password resets: how a user who forgot their password sets a new one.

The user asks with their email address and the wiki emails them a single-use
link that lives one hour, or as long as a system administrator set. As with an invitation, the link reaches the person
only by email and the database keeps only a hash of its token (ADR-0006).
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.models import PasswordReset, User
from course_work.password_rule import check_password
from course_work.security import hash_link_token, hash_password, new_link_token
from course_work.security_events import EventType, ObjectType
from course_work.services.link_lifetimes import link_lifetimes
from course_work.services.lockouts import Lockouts
from course_work.services.mail import Mailer, MailError, link_email
from course_work.services.sessions import end_sessions_of
from course_work.services.two_step_sign_in import forget_remembered_browsers

logger = logging.getLogger(__name__)

# A user is emailed at most one link in this time. Without it, whoever knows an
# address could void each link before its owner opens it, and fill their inbox.
RESET_LINK_INTERVAL = timedelta(minutes=1)

# The page of the frontend a reset link opens.
RESET_PASSWORD_PATH = "/reset-password"


class ResetLinkNotValid(Exception):
    """The link cannot be used. One refusal for every reason, so the answer does not say which. `user_id` is the user
    it was emailed to, when it names one, for its security event."""

    def __init__(self, user_id: UUID | None = None) -> None:
        super().__init__("This reset link is no longer valid. Ask for a new one")
        self.user_id = user_id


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
            # The row is locked so that requests arriving at once send one email.
            user = await self._session.scalar(select(User).where(User.email == email.lower()).with_for_update())
            if user is None or not user.is_active:
                return
            current = await self._session.get(PasswordReset, user.id)
            if current is not None and current.sent_at > self._now() - RESET_LINK_INTERVAL:
                # They were emailed a link a moment ago, and it stays the one that works.
                return
            token = new_link_token()
            sent_at = self._now()
            expires_at = sent_at + (await link_lifetimes(self._session)).reset_link
            current_link = {"token_hash": hash_link_token(token), "sent_at": sent_at, "expires_at": expires_at}
            # A user has one reset link at a time: asking again replaces it.
            await self._session.execute(
                insert(PasswordReset)
                .values(user_id=user.id, **current_link)
                .on_conflict_do_update(index_elements=[PasswordReset.user_id], set_=current_link)
            )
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
        try:
            await self._mailer.send(message)
        except MailError:
            # The person was already answered, and the answer never says whether
            # an email went out. They can ask again.
            logger.exception("A password reset email could not be sent")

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
        # The row is locked so that the same link used twice at once is used once.
        password_reset = await self._session.scalar(
            select(PasswordReset).where(PasswordReset.token_hash == hash_link_token(token)).with_for_update()
        )
        if password_reset is None:
            raise ResetLinkNotValid()
        if password_reset.expires_at <= self._now():
            raise ResetLinkNotValid(password_reset.user_id)
        user = await self._session.get(User, password_reset.user_id)
        if user is None or not user.is_active:
            raise ResetLinkNotValid(password_reset.user_id)

        check_password(password, email=user.email, name=user.full_name)

        user.password_hash = hash_password(password)
        await self._session.delete(password_reset)
        await self._lockouts.end_lockout_of(user)
        await forget_remembered_browsers(self._session, user)
        await end_sessions_of(self._session, user)
        await security_events.record(self._session, EventType.password_reset, actor=user, target=(ObjectType.user, user.id))
        await self._session.commit()
