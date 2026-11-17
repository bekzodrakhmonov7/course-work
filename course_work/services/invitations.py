"""Invitations: how an email address is offered a place among the wiki's users.

A system administrator invites an address; the wiki emails it a single-use
link. The link reaches the person only by email: nothing here returns it, and
the database keeps only a hash of its token (ADR-0006).
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from html import escape

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import GlobalRole, Invitation, InvitationStatus, User
from course_work.password_rule import check_password
from course_work.security import hash_link_token, hash_password, new_link_token
from course_work.services.mail import Email, Mailer, MailError

INVITATION_LIFETIME = timedelta(hours=72)

# The page of the frontend an invitation link opens. The token rides in the
# query string: <public address>/accept-invitation?token=<token>.
ACCEPT_INVITATION_PATH = "/accept-invitation"


class InvitationError(Exception):
    """A refused invitation operation. The message is fit to show a system administrator."""


class UserExists(InvitationError):
    def __init__(self) -> None:
        super().__init__("A user with this email address already exists")


class UserDeactivated(InvitationError):
    """The address belongs to a deactivated user, `user`, who can be reactivated instead."""

    def __init__(self, user: User) -> None:
        super().__init__("A deactivated user has this email address")
        self.user = user


class AlreadyInvited(InvitationError):
    def __init__(self) -> None:
        super().__init__("This email address already has an invitation. Send it again instead of inviting anew")


class EmailNotSent(InvitationError):
    def __init__(self) -> None:
        super().__init__("The invitation email could not be sent, so nobody was invited")


class InvitationNotValid(InvitationError):
    """The link cannot be accepted. One refusal for every reason, so the answer does not say which."""

    def __init__(self) -> None:
        super().__init__("This invitation is no longer valid. Ask a system administrator for a new one")


class Invitations:
    """The wiki's invitations, for one request."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        mailer: Mailer,
        public_url: str,
        wiki_name: str,
        now: Callable[[], datetime],
    ):
        self._session = session
        self._mailer = mailer
        self._public_url = public_url
        self._wiki_name = wiki_name
        self._now = now

    async def invite(self, *, email: str, role: GlobalRole, sender: User) -> Invitation:
        """Email `email` an invitation to become a user with the global role `role`.

        The invitation exists only if the email was handed to the mail server.
        """
        email = email.lower()
        sender_name = sender.full_name or sender.email
        sender_id = sender.id

        user = await self._session.scalar(select(User).where(User.email == email))
        if user is not None:
            raise UserExists() if user.is_active else UserDeactivated(user)
        # An expired invitation is still pending and still holds its address.
        pending = await self._session.scalar(
            select(Invitation).where(Invitation.email == email, Invitation.status == InvitationStatus.pending)
        )
        if pending is not None:
            raise AlreadyInvited()

        token = new_link_token()
        invitation = Invitation(
            email=email,
            role=role,
            token_hash=hash_link_token(token),
            invited_by_id=sender_id,
            expires_at=self._now() + INVITATION_LIFETIME,
        )
        self._session.add(invitation)
        try:
            await self._session.flush()
        except IntegrityError:
            # Someone invited the same address in the same moment; the database's rule decided.
            await self._session.rollback()
            raise AlreadyInvited() from None

        try:
            await self._mailer.send(
                invitation_email(
                    to=email,
                    wiki_name=self._wiki_name,
                    sender_name=sender_name,
                    link=f"{self._public_url}{ACCEPT_INVITATION_PATH}?token={token}",
                    expires_at=invitation.expires_at,
                )
            )
        except MailError:
            await self._session.rollback()
            raise EmailNotSent() from None

        await self._session.commit()
        await self._session.refresh(invitation)
        return invitation

    async def accept(self, *, token: str, full_name: str, password: str) -> User:
        """Make the invited person a user with the name and password they entered.

        Raises `InvitationNotValid` unless the token is that of a pending,
        unexpired invitation whose address has no user, and `PasswordRefused`
        when the password may not be set; the invitation then stays pending.
        """
        # The row is locked so that the same link accepted twice at once is accepted once.
        invitation = await self._session.scalar(
            select(Invitation).where(Invitation.token_hash == hash_link_token(token)).with_for_update()
        )
        if (
            invitation is None
            or invitation.status != InvitationStatus.pending
            or invitation.expires_at <= self._now()
        ):
            raise InvitationNotValid()
        if await self._session.scalar(select(User.id).where(User.email == invitation.email)) is not None:
            raise InvitationNotValid()

        check_password(password, email=invitation.email, name=full_name)

        user = User(
            email=invitation.email,
            password_hash=hash_password(password),
            full_name=full_name,
            role=invitation.role,
        )
        self._session.add(user)
        invitation.status = InvitationStatus.accepted
        try:
            await self._session.commit()
        except IntegrityError:
            # A user took the address in the same moment; the database's rule decided.
            await self._session.rollback()
            raise InvitationNotValid() from None
        await self._session.refresh(user)
        return user


def invitation_email(*, to: str, wiki_name: str, sender_name: str, link: str, expires_at: datetime) -> Email:
    expires = f"{expires_at.day} {expires_at:%B %Y, %H:%M} UTC"
    text = (
        f"Hello,\n\n"
        f"{sender_name} has invited you to {wiki_name}.\n\n"
        f"Open this link to choose your name and password:\n\n"
        f"{link}\n\n"
        f"The link works once and expires on {expires}.\n\n"
        f"If you did not expect this invitation, you can ignore this email.\n"
    )
    html = (
        f"<p>Hello,</p>"
        f"<p>{escape(sender_name)} has invited you to {escape(wiki_name)}.</p>"
        f'<p><a href="{escape(link)}">Accept the invitation</a> to choose your name and password.</p>'
        f"<p>If the link above does not open, copy this address into your browser:<br>{escape(link)}</p>"
        f"<p>The link works once and expires on {escape(expires)}.</p>"
        f"<p>If you did not expect this invitation, you can ignore this email.</p>"
    )
    return Email(to=to, subject=f"You are invited to {wiki_name}", text=text, html=html)
