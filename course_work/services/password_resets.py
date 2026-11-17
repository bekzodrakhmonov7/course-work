"""Password resets: how a user who forgot their password sets a new one.

The user asks with their email address and the wiki emails them a single-use
link that lives one hour. As with an invitation, the link reaches the person
only by email and the database keeps only a hash of its token (ADR-0006).
"""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from html import escape
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import PasswordReset, User
from course_work.password_rule import check_password
from course_work.security import hash_link_token, hash_password, new_link_token
from course_work.services.mail import Email, Mailer, MailError

logger = logging.getLogger(__name__)

RESET_LINK_LIFETIME = timedelta(hours=1)

# The page of the frontend a reset link opens. The token rides in the query
# string: <public address>/reset-password?token=<token>.
RESET_PASSWORD_PATH = "/reset-password"


class ResetLinkNotValid(Exception):
    """The link cannot be used. One refusal for every reason, so the answer does not say which."""

    def __init__(self) -> None:
        super().__init__("This reset link is no longer valid. Ask for a new one")


class PasswordResets:
    """The wiki's password resets, for one request."""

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

    async def request(self, *, email: str) -> None:
        """Email the active user with this address a reset link, voiding the one sent before.

        Nothing tells the caller whether that happened: an unknown address and
        a deactivated user get no email and no error. The email is sent after
        the request has been answered, so the answer does not wait for the mail
        server on one path and not on the other.
        """
        user = await self._session.scalar(select(User).where(User.email == email.lower()))
        if user is None or not user.is_active:
            return

        token = new_link_token()
        link = {"token_hash": hash_link_token(token), "expires_at": self._now() + RESET_LINK_LIFETIME}
        # A user has one reset link at a time: asking again replaces it.
        await self._session.execute(
            insert(PasswordReset)
            .values(user_id=user.id, **link)
            .on_conflict_do_update(index_elements=[PasswordReset.user_id], set_=link)
        )
        message = password_reset_email(
            to=user.email,
            wiki_name=self._wiki_name,
            link=f"{self._public_url}{RESET_PASSWORD_PATH}?token={token}",
            expires_at=link["expires_at"],
        )
        await self._session.commit()
        self._defer(self._send, message)

    async def _send(self, message: Email) -> None:
        try:
            await self._mailer.send(message)
        except MailError:
            # The person was already answered, and the answer never says whether
            # an email went out. They can ask again.
            logger.exception("A password reset email could not be sent")

    async def reset(self, *, token: str, password: str) -> User:
        """Set the password of the user the link was sent to. The link then stops working.

        Raises `ResetLinkNotValid` unless the token is that of the user's
        current, unexpired link and the user is active, and `PasswordRefused`
        when the password may not be set; the link then still works.
        """
        # The row is locked so that the same link used twice at once is used once.
        link = await self._session.scalar(
            select(PasswordReset).where(PasswordReset.token_hash == hash_link_token(token)).with_for_update()
        )
        if link is None or link.expires_at <= self._now():
            raise ResetLinkNotValid()
        user = await self._session.get(User, link.user_id)
        if user is None or not user.is_active:
            raise ResetLinkNotValid()

        check_password(password, email=user.email, name=user.full_name)

        user.password_hash = hash_password(password)
        await self._session.delete(link)
        await self._session.commit()
        await self._session.refresh(user)
        return user


def password_reset_email(*, to: str, wiki_name: str, link: str, expires_at: datetime) -> Email:
    expires = f"{expires_at.day} {expires_at:%B %Y, %H:%M} UTC"
    text = (
        f"Hello,\n\n"
        f"Someone asked to reset the password of your account at {wiki_name}.\n\n"
        f"Open this link to choose a new password:\n\n"
        f"{link}\n\n"
        f"The link works once and expires on {expires}.\n\n"
        f"If you did not ask for this, you can ignore this email: your password stays as it is.\n"
    )
    html = (
        f"<p>Hello,</p>"
        f"<p>Someone asked to reset the password of your account at {escape(wiki_name)}.</p>"
        f'<p><a href="{escape(link)}">Choose a new password</a>.</p>'
        f"<p>If the link above does not open, copy this address into your browser:<br>{escape(link)}</p>"
        f"<p>The link works once and expires on {escape(expires)}.</p>"
        f"<p>If you did not ask for this, you can ignore this email: your password stays as it is.</p>"
    )
    return Email(to=to, subject=f"Reset your password at {wiki_name}", text=text, html=html)
