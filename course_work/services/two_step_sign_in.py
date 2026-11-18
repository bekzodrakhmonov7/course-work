"""Two-step sign-in: a user's authenticator, and the code it gives after the password (ADR-0010).

The codes follow RFC 6238. The secret they are worked out from is kept
encrypted, so a copy of the database gives nobody a second step.
"""

import hmac
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

import pyotp
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Authenticator, User
from course_work.services.mail import Email, Mailer, MailError, notice_email

logger = logging.getLogger(__name__)

CODE_DIGITS = 6
CODE_STEP_SECONDS = 30
# A code is accepted this many steps early or late: clocks differ, and typing takes time.
CODE_STEP_TOLERANCE = 1
# 160 bits, in base32.
_SECRET_LENGTH = 32


class CodeNeeded(Exception):
    """The password was right and the user has an authenticator: sign-in needs a code from it."""

    def __init__(self) -> None:
        super().__init__("Enter the code from your authenticator.")


class WrongCode(Exception):
    """The code is not one the authenticator gives now, or it was accepted before."""

    def __init__(self, *, at_sign_in: bool = False) -> None:
        super().__init__("That code is not correct.")
        # At sign-in the refusal is that of a failed sign-in; inside a session it must not look like the session ended.
        self.at_sign_in = at_sign_in


class SetUpRefused(Exception):
    """Set-up cannot go on from where the user's authenticator stands. `str()` of it says why."""


class TwoStepSignIn:
    """The wiki's two-step sign-in, for one request.

    `check_at_sign_in` is a part of the sign-in attempt, and whoever records
    the attempt's outcome commits. `begin_set_up` and `complete_set_up` commit.
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        mailer: Mailer,
        wiki_name: str,
        now: Callable[[], datetime],
        defer: Callable[..., Any],
        secret_key: bytes,
    ):
        self._session = session
        self._mailer = mailer
        self._wiki_name = wiki_name
        self._now = now
        # Runs a call once the request has been answered.
        self._defer = defer
        self._fernet = Fernet(secret_key)

    async def begin_set_up(self, user: User) -> tuple[str, str]:
        """Start setting up an authenticator for the user: the secret, and its `otpauth://` address for a QR code.

        Nothing changes for sign-in until a first code is accepted. Beginning
        again replaces the pending set-up. The caller has checked the password.

        Raises `SetUpRefused` when the user has an authenticator.
        """
        secret = pyotp.random_base32(_SECRET_LENGTH)
        pending = {"secret_encrypted": self._fernet.encrypt(secret.encode()).decode()}
        replaced = await self._session.scalar(
            insert(Authenticator)
            .values(user_id=user.id, **pending)
            .on_conflict_do_update(
                index_elements=[Authenticator.user_id], set_=pending, where=Authenticator.confirmed_at.is_(None)
            )
            .returning(Authenticator.user_id)
        )
        if replaced is None:
            raise SetUpRefused("An authenticator is already set up.")
        address = self._codes(secret).provisioning_uri(name=user.email, issuer_name=self._wiki_name)
        await self._session.commit()
        return secret, address

    async def complete_set_up(self, user: User, *, code: str) -> None:
        """Confirm the pending set-up with a first code. From now on the user signs in with a code.

        The user is emailed that it happened. Commits.

        Raises `SetUpRefused` when no set-up is pending and `WrongCode` when the code is not right.
        """
        authenticator = await self._locked_authenticator_of(user)
        if authenticator is None or authenticator.confirmed_at is not None:
            raise SetUpRefused("Begin setting up an authenticator first.")
        if not self._accept(authenticator, code):
            raise WrongCode()
        authenticator.confirmed_at = self._now()
        email = user.email
        await self._session.commit()
        # A warning: the application sets up no logging, so INFO is never written.
        logger.warning("Authenticator set up for %r", email)
        self._defer(
            self._send,
            notice_email(
                to=email,
                subject=f"An authenticator was set up for your account at {self._wiki_name}",
                what_happened=(
                    f"An authenticator was set up for your account at {self._wiki_name}. "
                    "From now on, signing in asks for a code from it after your password."
                ),
            ),
        )

    async def check_at_sign_in(self, user: User, *, code: str | None) -> None:
        """Judge the second step of a sign-in whose password was right. The caller commits.

        A user without an authenticator passes. Raises `CodeNeeded` when the
        user has one and no code came, and `WrongCode` when the code is not right.
        """
        authenticator = await self._locked_authenticator_of(user)
        if authenticator is None or authenticator.confirmed_at is None:
            return
        if not code:
            raise CodeNeeded()
        if not self._accept(authenticator, code):
            raise WrongCode(at_sign_in=True)

    async def _locked_authenticator_of(self, user: User) -> Authenticator | None:
        # The row is locked so that the same code sent twice at once is accepted once.
        return await self._session.scalar(
            select(Authenticator).where(Authenticator.user_id == user.id).with_for_update()
        )

    def _codes(self, secret: str) -> pyotp.TOTP:
        return pyotp.TOTP(secret, digits=CODE_DIGITS, interval=CODE_STEP_SECONDS)

    def _accept(self, authenticator: Authenticator, code: str) -> bool:
        """Whether the code is the authenticator's for a step near now that is later than the last accepted one.

        If so the step is noted, and the code will not pass again.
        """
        code = "".join(code.split())
        codes = self._codes(self._fernet.decrypt(authenticator.secret_encrypted.encode()).decode())
        current_step = codes.timecode(self._now())
        for step in range(current_step - CODE_STEP_TOLERANCE, current_step + CODE_STEP_TOLERANCE + 1):
            if authenticator.last_accepted_step is not None and step <= authenticator.last_accepted_step:
                continue
            if hmac.compare_digest(codes.at(step * CODE_STEP_SECONDS).encode(), code.encode()):
                authenticator.last_accepted_step = step
                return True
        return False

    async def _send(self, email: Email) -> None:
        try:
            await self._mailer.send(email)
        except MailError:
            # The person was already answered; the notice is lost, the change stands.
            logger.exception("An email about an authenticator could not be sent")
