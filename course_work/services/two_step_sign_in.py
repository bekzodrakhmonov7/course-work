"""Two-step sign-in: a user's authenticator, and the code it gives after the password (ADR-0010).

The codes follow RFC 6238. The secret they are worked out from is kept
encrypted, so a copy of the database gives nobody a second step. A recovery
code is accepted once in place of a code, and only its hash is kept. A
remembered browser is spared the code, never the password, for a time (ADR-0011).
"""

import base64
import binascii
import hashlib
import hmac
import logging
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import pyotp
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.data_keys import DataKeys, DecryptionRefused, KeyNotInTheFile, NotEncrypted, naming
from course_work.models import (
    REMEMBERED_BROWSER_DAYS,
    Authenticator,
    RecoveryCode,
    RememberedBrowser,
    TwoStepSignInRequirement,
    TwoStepSignInSettings,
    User,
)
from course_work.security import hash_link_token, new_link_token
from course_work.security_events import EventType, ObjectType
from course_work.services.mail import Email, Mailer, MailError, notice_email

logger = logging.getLogger(__name__)

CODE_DIGITS = 6
CODE_STEP_SECONDS = 30
# A code is accepted this many steps early or late: clocks differ, and typing takes time.
CODE_STEP_TOLERANCE = 1
# 160 bits, in base32.
_SECRET_LENGTH = 32
RECOVERY_CODES_IN_A_SET = 10
# 80 random bits: too many to guess, even for whoever holds the hashes.
_RECOVERY_CODE_BYTES = 10
# The bounds of the period a system administrator sets: for how many days a remembered browser
# is not asked for a code, from the code it was remembered with.
REMEMBERED_BROWSER_DAYS_AT_LEAST = 1
# A record older than this counts under no period.
REMEMBERED_BROWSER_DAYS_AT_MOST = 30
_SETTINGS_ID = 1


@dataclass(frozen=True)
class SetUpBegun:
    """What the user's authenticator app needs: the secret, and the same as the address a QR code carries."""

    secret: str
    otpauth_uri: str


class CodeNeeded(Exception):
    """The password was right and the user has an authenticator: sign-in needs a code from it."""

    def __init__(self, *, remembered_browser_days: int | None) -> None:
        super().__init__("Enter the code from your authenticator.")
        # For how many days the browser may be remembered with the code; None while remembering is switched off.
        self.remembered_browser_days = remembered_browser_days


class WrongCode(Exception):
    """The code is not one the authenticator gives now, or it was accepted before."""

    def __init__(self) -> None:
        super().__init__("That code is not correct.")


class NoAuthenticator(Exception):
    """What was asked is done with an authenticator, and the user has none."""

    def __init__(self, message: str = "No authenticator is set up.") -> None:
        super().__init__(message)


class AuthenticatorUnreadable(Exception):
    """The stored secret was encrypted with a key the wiki no longer has: no code can be judged until a reset."""

    def __init__(self) -> None:
        super().__init__(
            "Your authenticator can no longer be read by this wiki. Ask a system administrator to reset it."
        )


class SetUpRefused(Exception):
    """Set-up cannot go on from where the user's authenticator stands. `str()` of it says why."""


class SetUpDue(Exception):
    """The session is a set-up session: it opens nothing until the user has set up an authenticator."""

    def __init__(self) -> None:
        super().__init__("Set up an authenticator to go on.")


class RequiredOfEveryone(Exception):
    """What was asked would leave a user without an authenticator while two-step sign-in is required."""

    def __init__(self) -> None:
        super().__init__("Two-step sign-in is required of everyone, so an authenticator cannot be turned off.")


class TwoStepSignIn:
    """The wiki's two-step sign-in, for one request.

    `check_at_sign_in` is a part of the sign-in attempt, and whoever records
    the attempt's outcome commits. The others commit.
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        mailer: Mailer,
        wiki_name: str,
        now: Callable[[], datetime],
        defer: Callable[..., Any],
        data_keys: DataKeys,
    ):
        self._session = session
        self._mailer = mailer
        self._wiki_name = wiki_name
        self._now = now
        # Runs a call once the request has been answered.
        self._defer = defer
        self._data_keys = data_keys

    async def requirement(self) -> TwoStepSignInRequirement:
        """The two-step sign-in requirement; `optional` until a system administrator changes it."""
        return (
            await self._session.scalar(select(TwoStepSignInSettings.requirement)) or TwoStepSignInRequirement.optional
        )

    async def is_required(self) -> bool:
        """Whether two-step sign-in is required of every user."""
        return await self.requirement() is TwoStepSignInRequirement.required

    async def set_requirement(self, requirement: TwoStepSignInRequirement, *, by: User) -> None:
        """Set the two-step sign-in requirement for the whole wiki. Nobody's authenticator changes. Commits.

        The caller has checked that `by` is a system administrator.

        Raises `NoAuthenticator` when `by` would require of everyone what they have not done themselves.
        """
        if requirement is TwoStepSignInRequirement.required and not await self._has_authenticator(by):
            raise NoAuthenticator("Set up your own authenticator before requiring two-step sign-in of everyone.")
        await security_events.record(
            self._session, EventType.two_step_sign_in_requirement_set, actor=by, details={"requirement": requirement}
        )
        await self._change_settings(requirement=requirement)

    async def remembered_browser_days(self) -> int | None:
        """For how many days a browser is remembered; None while remembering is switched off."""
        settings = (await self._session.execute(select(TwoStepSignInSettings.remembered_browser_days))).first()
        return settings[0] if settings else REMEMBERED_BROWSER_DAYS

    async def set_remembered_browser_days(self, days: int | None, *, by: User) -> None:
        """Set for how many days a browser is remembered, or with None switch remembering off. Commits.

        It holds from now for browsers already remembered too: whether one
        counts is worked out from when it was remembered. The caller has checked
        that `by` is a system administrator and that `days` is within its bounds.
        """
        await security_events.record(
            self._session,
            EventType.remembered_browsers_period_set,
            actor=by,
            details={"days": days, "switched_off": days is None},
        )
        await self._change_settings(remembered_browser_days=days)

    async def _change_settings(self, **changed: Any) -> None:
        """Change the wiki-wide settings named; the others stay, or start as they are on a fresh database. Commits."""
        await self._session.execute(
            insert(TwoStepSignInSettings)
            .values(id=_SETTINGS_ID, **{"requirement": TwoStepSignInRequirement.optional, **changed})
            .on_conflict_do_update(index_elements=[TwoStepSignInSettings.id], set_=changed)
        )
        await self._session.commit()

    async def set_up_is_due(self, user: User) -> bool:
        """Whether the user, password proved, gets a set-up session: required of everyone, and no authenticator."""
        return await self.is_required() and not await self._has_authenticator(user)

    async def _has_authenticator(self, user: User) -> bool:
        # Asked of the database now, by the one definition of having an authenticator.
        return bool(await self._session.scalar(select(User.has_authenticator).where(User.id == user.id)))

    async def begin_set_up(self, user: User) -> SetUpBegun:
        """Start setting up an authenticator for the user: the secret, and its `otpauth://` address for a QR code.

        Nothing changes for sign-in until a first code is accepted. Beginning
        again replaces the pending set-up. The caller has checked the password.

        Raises `SetUpRefused` when the user has an authenticator.
        """
        secret, secret_encrypted = self._new_secret(user.id)
        pending = {"secret_encrypted": secret_encrypted}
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
        begun = self._set_up_begun(user, secret)
        await self._session.commit()
        return begun

    async def begin_move(self, user: User, *, code: str) -> SetUpBegun:
        """Start moving the user's authenticator to another device: a new secret, and its `otpauth://` address.

        The authenticator the user has works until a first code from the new
        device is accepted by `complete_set_up`. Beginning again replaces the
        new secret. The caller has checked the password; `code` is a code from
        the authenticator the user has. Commits.

        Raises `NoAuthenticator` when the user has none and `WrongCode` when the code is not right.
        """
        authenticator = await self._authenticator_proved_by(user, code)
        secret, authenticator.pending_secret_encrypted = self._new_secret(user.id)
        begun = self._set_up_begun(user, secret)
        await self._session.commit()
        return begun

    async def complete_set_up(self, user: User, *, code: str) -> list[str]:
        """Confirm the pending set-up, or the move that was begun, with a first code from the new device.

        From now on the user signs in with a code from that device; after a
        move the device they had no longer gives one. Returns the user's new
        recovery codes, which are shown this once; an older set is void. The
        user is emailed that it happened. Commits.

        Raises `SetUpRefused` when neither is pending and `WrongCode` when the code is not right.
        """
        authenticator = await self._locked_record_of(user)
        moving = authenticator is not None and authenticator.confirmed_at is not None
        new_secret = authenticator and (
            authenticator.pending_secret_encrypted if moving else authenticator.secret_encrypted
        )
        if new_secret is None:
            raise SetUpRefused("Begin setting up an authenticator first.")
        step = self._step_of(new_secret, user.id, code, after=None)
        if step is None:
            raise WrongCode()
        authenticator.secret_encrypted = new_secret
        authenticator.pending_secret_encrypted = None
        authenticator.last_accepted_step = step
        authenticator.confirmed_at = self._now()
        email = user.email
        recovery_codes = await self._issue_recovery_codes(user)
        await forget_remembered_browsers(self._session, user)
        await security_events.record(
            self._session,
            EventType.authenticator_moved if moving else EventType.authenticator_set_up,
            actor=user,
            target=(ObjectType.user, user.id),
        )
        await self._session.commit()
        if moving:
            self._notify(
                email,
                f"Your authenticator at {self._wiki_name} was moved to another device",
                "From now on, signing in asks for a code from the authenticator on that device, "
                "and the recovery codes you had no longer work.",
            )
        else:
            self._notify(
                email,
                f"An authenticator was set up for your account at {self._wiki_name}",
                "From now on, signing in asks for a code from it after your password.",
            )
        return recovery_codes

    async def turn_off(self, user: User, *, code: str) -> None:
        """Remove the user's authenticator, recovery codes and remembered browsers. Sign-in is the password alone again.

        Commits.

        The caller has checked the password; `code` is a code from the
        authenticator. The user is emailed that it happened.

        Raises `RequiredOfEveryone` while two-step sign-in is required, `NoAuthenticator`
        when the user has none and `WrongCode` when the code is not right.
        """
        if await self.is_required():
            raise RequiredOfEveryone()
        authenticator = await self._authenticator_proved_by(user, code)
        email = user.email
        await self._remove(authenticator, user)
        await security_events.record(
            self._session, EventType.authenticator_turned_off, actor=user, target=(ObjectType.user, user.id)
        )
        await self._session.commit()
        self._notify(
            email,
            f"The authenticator of your account at {self._wiki_name} was turned off",
            "From now on, signing in asks for your password only.",
        )

    async def reset(self, user: User, *, by: User | None) -> None:
        """Remove the user's authenticator, recovery codes and remembered browsers on a system administrator's word.

        For a user who lost their device and their recovery codes: nothing is
        proved. `by` is the system administrator who did it, for its security
        event, or None for the command run on the server. The user is
        emailed that it happened; a session of theirs that is open keeps
        working. Commits.

        The caller has checked that the user is not the system administrator who asks.

        Raises `NoAuthenticator` when the user has none; nothing changes then.
        """
        authenticator = await self._locked_authenticator_of(user)
        if authenticator is None:
            raise NoAuthenticator("This user has no authenticator set up.")
        email = user.email
        await self._remove(authenticator, user)
        await security_events.record(
            self._session,
            EventType.authenticator_reset,
            actor=by,
            target=(ObjectType.user, user.id),
            details={"by_command": by is None},
        )
        await self._session.commit()
        self._notify(
            email,
            f"A system administrator reset the authenticator of your account at {self._wiki_name}",
            "The authenticator and the recovery codes you had no longer work.",
        )

    async def _remove(self, authenticator: Authenticator, user: User) -> None:
        """Remove the user's authenticator, recovery codes and remembered browsers. The caller commits."""
        await self._session.delete(authenticator)
        await self._session.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
        await forget_remembered_browsers(self._session, user)

    async def check_at_sign_in(self, user: User, *, code: str | None) -> int | None:
        """Judge the second step of a sign-in whose password was right. The caller commits.

        A user without an authenticator passes. `code` is a code from the
        authenticator or, in its place, a recovery code. A recovery code is
        spent by this, the user is emailed, and the answer is how many they
        have left; otherwise the answer is None.

        Raises `CodeNeeded` when the user has an authenticator and no code
        came, and `WrongCode` when the code is not right.
        """
        authenticator = await self._locked_authenticator_of(user)
        if authenticator is None:
            return None
        if not code:
            raise CodeNeeded(remembered_browser_days=await self.remembered_browser_days())
        if self._accept(authenticator, code):
            return None
        # Whoever holds the authenticator's row is the only one spending this user's recovery codes.
        spent = await self._session.scalar(
            update(RecoveryCode)
            .where(
                RecoveryCode.user_id == user.id,
                RecoveryCode.code_hash == _recovery_code_hash(code),
                RecoveryCode.used_at.is_(None),
            )
            .values(used_at=self._now())
            .returning(RecoveryCode.code_hash)
        )
        if spent is None:
            raise WrongCode()
        left = await self._session.scalar(
            select(func.count())
            .select_from(RecoveryCode)
            .where(RecoveryCode.user_id == user.id, RecoveryCode.used_at.is_(None))
        )
        await security_events.record(
            self._session,
            EventType.recovery_code_used,
            actor=user,
            target=(ObjectType.user, user.id),
            details={"left": left},
        )
        are_left = "1 recovery code is left" if left == 1 else f"{left} recovery codes are left"
        self._defer(
            self._send,
            notice_email(
                to=user.email,
                subject=f"A recovery code was used to sign in to your account at {self._wiki_name}",
                what_happened=(
                    f"A recovery code was used to sign in to your account at {self._wiki_name}. {are_left}."
                ),
            ),
        )
        return left

    async def is_remembered_browser(self, user: User, *, token: str) -> bool:
        """Whether the token is that of a remembered browser of this user, remembered within the period in force now.

        No browser is one while remembering is switched off.
        """
        days = await self.remembered_browser_days()
        if days is None:
            return False
        since = self._now() - timedelta(days=days)
        return bool(
            await self._session.scalar(
                select(RememberedBrowser.token_hash).where(
                    RememberedBrowser.user_id == user.id,
                    RememberedBrowser.token_hash == hash_link_token(token),
                    RememberedBrowser.remembered_at > since,
                )
            )
        )

    async def remember_browser(self, user: User) -> str | None:
        """Remember a browser of the user from now: the token it keeps, which is not stored. The caller commits.

        The caller has just accepted a code from the user's authenticator.
        Records too old to count under any period are deleted in passing.
        While remembering is switched off nothing is remembered and the answer is None.
        """
        if await self.remembered_browser_days() is None:
            return None
        now = self._now()
        await self._session.execute(
            delete(RememberedBrowser).where(
                RememberedBrowser.remembered_at <= now - timedelta(days=REMEMBERED_BROWSER_DAYS_AT_MOST)
            )
        )
        token = new_link_token()
        self._session.add(RememberedBrowser(token_hash=hash_link_token(token), user_id=user.id, remembered_at=now))
        return token

    async def new_recovery_codes(self, user: User, *, code: str) -> list[str]:
        """Give the user a new set of recovery codes, shown this once. The old set is void from now. Commits.

        The caller has checked the password. `code` is a code from the
        authenticator; a recovery code does not do.

        Raises `NoAuthenticator` when the user has none and `WrongCode` when the code is not right.
        """
        await self._authenticator_proved_by(user, code)
        recovery_codes = await self._issue_recovery_codes(user)
        await security_events.record(
            self._session, EventType.recovery_codes_renewed, actor=user, target=(ObjectType.user, user.id)
        )
        await self._session.commit()
        return recovery_codes

    async def _issue_recovery_codes(self, user: User) -> list[str]:
        """Give the user a new set of recovery codes, voiding the set they had. The caller commits."""
        await self._session.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
        codes = [_new_recovery_code() for _ in range(RECOVERY_CODES_IN_A_SET)]
        self._session.add_all(RecoveryCode(user_id=user.id, code_hash=_recovery_code_hash(code)) for code in codes)
        return codes

    async def _authenticator_proved_by(self, user: User, code: str) -> Authenticator:
        """The user's authenticator, locked, once `code` is accepted as a code from it."""
        authenticator = await self._locked_authenticator_of(user)
        if authenticator is None:
            raise NoAuthenticator()
        if not self._accept(authenticator, code):
            raise WrongCode()
        return authenticator

    async def _locked_authenticator_of(self, user: User) -> Authenticator | None:
        """The user's authenticator, locked; None while they have none, a pending set-up included."""
        record = await self._locked_record_of(user)
        return record if record is not None and record.confirmed_at is not None else None

    async def _locked_record_of(self, user: User) -> Authenticator | None:
        """The user's authenticator or pending set-up, locked."""
        # The row is locked so that the same code sent twice at once is accepted once.
        return await self._session.scalar(
            select(Authenticator).where(Authenticator.user_id == user.id).with_for_update()
        )

    def _totp(self, secret: str) -> pyotp.TOTP:
        return pyotp.TOTP(secret, digits=CODE_DIGITS, interval=CODE_STEP_SECONDS)

    def _accept(self, authenticator: Authenticator, code: str) -> bool:
        """Whether the code is the authenticator's for a step near now that is later than the last accepted one.

        If so the step is noted, and the code will not pass again.
        """
        step = self._step_of(
            authenticator.secret_encrypted, authenticator.user_id, code, after=authenticator.last_accepted_step
        )
        if step is None:
            return False
        authenticator.last_accepted_step = step
        return True

    def _step_of(self, secret_encrypted: str, user_id: UUID, code: str, *, after: int | None) -> int | None:
        """The time step near now, later than `after`, for which the user's secret gives this code; None if there is
        none."""
        code = "".join(code.split())
        try:
            secret = self._data_keys.decrypt(_encrypted(secret_encrypted), _place_of(user_id)).decode()
        except DecryptionRefused as refused:
            # Its data key was removed from the file, or it is not this user's; the README says the way out.
            if isinstance(refused, KeyNotInTheFile):
                logger.error("An authenticator's secret needs data key %d, not in the data-keys file", refused.number)
            else:
                logger.error("An authenticator's secret cannot be decrypted: it is not this user's or not encrypted")
            raise AuthenticatorUnreadable() from None
        totp = self._totp(secret)
        current_step = totp.timecode(self._now())
        for step in range(current_step - CODE_STEP_TOLERANCE, current_step + CODE_STEP_TOLERANCE + 1):
            if after is not None and step <= after:
                continue
            if hmac.compare_digest(totp.at(step * CODE_STEP_SECONDS).encode(), code.encode()):
                return step
        return None

    def _new_secret(self, user_id: UUID) -> tuple[str, str]:
        """A new secret of the user: as the authenticator app takes it, and as the database keeps it."""
        secret = pyotp.random_base32(_SECRET_LENGTH)
        return secret, _kept(self._data_keys.encrypt(secret.encode(), _place_of(user_id)))

    def _set_up_begun(self, user: User, secret: str) -> SetUpBegun:
        address = self._totp(secret).provisioning_uri(name=user.email, issuer_name=self._wiki_name)
        return SetUpBegun(secret=secret, otpauth_uri=address)

    def _notify(self, to: str, subject: str, then: str) -> None:
        """Email the user, once the request is answered, that `subject` happened and what follows from it."""
        self._defer(self._send, notice_email(to=to, subject=subject, what_happened=f"{subject}. {then}"))

    async def _send(self, email: Email) -> None:
        try:
            await self._mailer.send(email)
        except MailError:
            # The person was already answered; the notice is lost, the change stands.
            logger.exception("An email about an authenticator could not be sent")


async def forget_remembered_browsers(session: AsyncSession, user: User) -> None:
    """Forget all remembered browsers of the user: each is asked for a code again. The caller commits."""
    await session.execute(delete(RememberedBrowser).where(RememberedBrowser.user_id == user.id))


def _new_recovery_code() -> str:
    """A random recovery code, in groups of four for reading."""
    code = base64.b32encode(secrets.token_bytes(_RECOVERY_CODE_BYTES)).decode()
    return "-".join(code[start : start + 4] for start in range(0, len(code), 4))


def _recovery_code_hash(code: str) -> str:
    """What the database keeps of a recovery code. Letter case and separators, as typed, do not matter."""
    return hashlib.sha256(re.sub(r"[^A-Z0-9]", "", code.upper()).encode()).hexdigest()


def _place_of(user_id: UUID) -> str:
    """The place an authenticator's secret is encrypted for: its user, so that it is never read as another's."""
    return f"authenticator of user {user_id}"


def _kept(encrypted: bytes) -> str:
    """An encrypted secret as the database keeps it: in base64."""
    return base64.b64encode(encrypted).decode()


def _encrypted(kept: str) -> bytes:
    """An encrypted secret as the database keeps it, back to its bytes. Raises `NotEncrypted` if it is no base64."""
    try:
        return base64.b64decode(kept, validate=True)
    except (binascii.Error, ValueError):
        raise NotEncrypted("The data is not in the format the data keys write.") from None


_SECRET_COLUMNS = ("secret_encrypted", "pending_secret_encrypted")


async def re_encrypt_secrets(session: AsyncSession, data_keys: DataKeys) -> int:
    """Re-encrypt to the newest data key every authenticator secret, a pending one too, not already under it; how many
    were. Each authenticator is committed on its own, so a run stopped halfway is run again.

    Raises the `ItemRefused` of the first secret that cannot be read, naming its user, having committed those before
    it.
    """
    done = 0
    for user_id in (await session.scalars(select(Authenticator.user_id).order_by(Authenticator.user_id))).all():
        authenticator = await session.scalar(
            select(Authenticator).where(Authenticator.user_id == user_id).with_for_update()
        )
        if authenticator is None:
            # Removed since the list was read.
            await session.commit()
            continue
        for column in _SECRET_COLUMNS:
            kept = getattr(authenticator, column)
            if kept is None:
                continue
            with naming(f"The authenticator of user {user_id}"):
                encrypted = data_keys.re_encrypted(_encrypted(kept), _place_of(user_id))
            if encrypted is not None:
                setattr(authenticator, column, _kept(encrypted))
                done += 1
        await session.commit()
    return done


async def secret_key_numbers(session: AsyncSession, data_keys: DataKeys) -> set[int]:
    """The numbers of the data keys the authenticator secrets, pending ones too, are encrypted with, as each names its
    own; none is decrypted.

    Raises the `ItemRefused` of the first secret not encrypted by the wiki, naming its user.
    """
    numbers = set()
    for user_id, *kept in await session.execute(
        select(Authenticator.user_id, *(getattr(Authenticator, column) for column in _SECRET_COLUMNS))
    ):
        for one in kept:
            if one is not None:
                with naming(f"The authenticator of user {user_id}"):
                    numbers.add(data_keys.number_of(_encrypted(one)))
    return numbers
