"""Invitations: how an email address is offered a place among the wiki's users.

A system administrator invites an address; the wiki emails it a single-use
link. The link reaches the person only by email: nothing here returns it, and
the database keeps only a hash of its token (ADR-0006).
"""

import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work import security_events
from course_work.models import GlobalRole, Invitation, InvitationStatus, User
from course_work.password_rule import PASSWORD_RULE, check_password
from course_work.security import hash_link_token, hash_password, new_link_token
from course_work.security_events import EventType, ObjectType
from course_work.services.link_lifetimes import link_lifetimes
from course_work.services.mail import Mailer, MailError, link_email

# The page of the frontend an invitation link opens.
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
    def __init__(self, consequence: str = "nobody was invited") -> None:
        super().__init__(f"The invitation email could not be sent, so {consequence}")


class InvitationNotFound(InvitationError):
    """No invitation a system administrator can still manage has this id."""

    def __init__(self) -> None:
        super().__init__("This invitation does not exist or is no longer pending")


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
            expires_at=self._now() + (await link_lifetimes(self._session)).invitation,
        )
        self._session.add(invitation)
        try:
            await self._session.flush()
        except IntegrityError:
            # Someone invited the same address in the same moment; the database's rule decided.
            await self._session.rollback()
            raise AlreadyInvited() from None

        await self._email_link(invitation, token, sender_name=sender_name, or_else="nobody was invited")
        await security_events.record(
            self._session,
            EventType.invitation_sent,
            actor=sender,
            target=(ObjectType.invitation, invitation.id),
            details={"role": role},
        )
        await self._session.commit()
        await self._session.refresh(invitation)
        return invitation

    async def listed(self) -> list[Invitation]:
        """The invitations that still need attention, newest first: the pending ones, expired or not.

        Each has its sender loaded as `invited_by`.
        """
        return list(
            await self._session.scalars(
                select(Invitation)
                .where(Invitation.status == InvitationStatus.pending)
                .options(selectinload(Invitation.invited_by))
                .order_by(Invitation.created_at.desc(), Invitation.id)
            )
        )

    def is_expired(self, invitation: Invitation) -> bool:
        return invitation.expires_at <= self._now()

    async def resend(self, invitation_id: uuid.UUID, *, sender: User) -> Invitation:
        """Email the invitation's address a new link, good for the invitation lifetime in force from now.

        The link sent before stops working, and `sender` becomes who sent the
        invitation. If the email cannot be sent, the invitation is as it was:
        its earlier link and expiry stand.
        """
        sender_name = sender.full_name or sender.email
        sender_id = sender.id
        invitation = await self._pending(invitation_id)

        token = new_link_token()
        invitation.token_hash = hash_link_token(token)
        invitation.expires_at = self._now() + (await link_lifetimes(self._session)).invitation
        invitation.invited_by_id = sender_id
        await self._session.flush()
        await self._email_link(
            invitation, token, sender_name=sender_name, or_else="the invitation is as it was before"
        )
        await security_events.record(
            self._session, EventType.invitation_resent, actor=sender, target=(ObjectType.invitation, invitation.id)
        )
        await self._session.commit()
        await self._session.refresh(invitation)
        return invitation

    async def revoke(self, invitation_id: uuid.UUID, *, by: User) -> None:
        """Make the invitation's link invalid at once and free its address to be invited again."""
        invitation = await self._pending(invitation_id)
        invitation.status = InvitationStatus.revoked
        await security_events.record(
            self._session, EventType.invitation_revoked, actor=by, target=(ObjectType.invitation, invitation.id)
        )
        await self._session.commit()

    async def _pending(self, invitation_id: uuid.UUID) -> Invitation:
        """The pending invitation with this id, expired or not, locked against a concurrent acceptance."""
        invitation = await self._session.scalar(
            select(Invitation)
            .where(Invitation.id == invitation_id, Invitation.status == InvitationStatus.pending)
            .with_for_update()
        )
        if invitation is None:
            raise InvitationNotFound()
        return invitation

    async def _email_link(self, invitation: Invitation, token: str, *, sender_name: str, or_else: str) -> None:
        """Send the link that carries `token`. If that fails, nothing changed in this request is kept."""
        try:
            await self._mailer.send(
                link_email(
                    to=invitation.email,
                    subject=f"You are invited to {self._wiki_name}",
                    opening=f"{sender_name} has invited you to {self._wiki_name}.",
                    purpose="choose your name and password",
                    link_label="Accept the invitation",
                    after_link_label=" to choose your name and password",
                    closing="If you did not expect this invitation, you can ignore this email.",
                    public_url=self._public_url,
                    path=ACCEPT_INVITATION_PATH,
                    token=token,
                    expires_at=invitation.expires_at,
                )
            )
        except MailError:
            await self._session.rollback()
            raise EmailNotSent(or_else) from None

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

        check_password(password, email=invitation.email, name=full_name, **await PASSWORD_RULE.get(self._session))

        user = User(
            email=invitation.email,
            password_hash=hash_password(password),
            full_name=full_name,
            role=invitation.role,
        )
        self._session.add(user)
        invitation.status = InvitationStatus.accepted
        try:
            await self._session.flush()
            await security_events.record(
                self._session,
                EventType.invitation_accepted,
                actor=user,
                target=(ObjectType.invitation, invitation.id),
                details={"role": invitation.role},
            )
            await self._session.commit()
        except IntegrityError:
            # A user took the address in the same moment; the database's rule decided.
            await self._session.rollback()
            raise InvitationNotValid() from None
        await self._session.refresh(user)
        return user
