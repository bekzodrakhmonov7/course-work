"""The command that creates the first system administrator.

The operator installing the wiki runs it on the server, once, after the
migrations:

    uv run python -m course_work.first_system_administrator

It asks in the terminal for an email address, a name and a password (the
password twice, without echo), applies the password rule, and creates an
active user with the global role `admin` who owns the starter hub. It takes no
command-line arguments, so a password cannot end up in the shell history or
the process list.

Once any user exists, active or deactivated, it refuses and changes nothing:
it is how the first user appears, not a way around invitations.
"""

import argparse
import asyncio
import getpass
import logging
import sys
from collections.abc import Callable, Sequence

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.database import act_for
from course_work.bootstrap import bootstrap_starter_hub
from course_work.config import get_settings
from course_work.deps import get_now
from course_work.models import GlobalRole, User
from course_work.password_rule import PASSWORD_RULE, PasswordRefused, check_password
from course_work.security import hash_password
from course_work.services.attachments import AttachmentLimits, Attachments, Storage
from course_work.services.pages import Pages

logger = logging.getLogger(__name__)

_NAME_MAX_LENGTH = 200


class Refused(Exception):
    """The command did not create the first system administrator; the message says why."""


async def create_first_system_administrator(
    sessions: async_sessionmaker[AsyncSession],
    *,
    storage: Storage,
    ask: Callable[[str], str] = input,
    ask_secret: Callable[[str], str] = getpass.getpass,
) -> User:
    """Ask for an email address, a name and a password, and create the first system administrator.

    `ask(prompt)` returns a line typed with echo, `ask_secret(prompt)` one typed
    without; the password is only ever asked through `ask_secret`. Raises
    `Refused`, having stored nothing, when a user already exists or an answer
    is not acceptable. The starter hub and its page are created for the new
    user; the page is in the search index once the indexing worker has run.
    """
    async with sessions() as session:
        await _refuse_if_a_user_exists(session)

    email = _email_address(ask("Email address: "))
    name = _name(ask("Name: "))
    password = ask_secret("Password: ")
    async with sessions() as session:
        lengths = await PASSWORD_RULE.get(session)
    try:
        check_password(password, email=email, name=name, **lengths)
    except PasswordRefused as refusal:
        raise Refused(str(refusal)) from None
    if ask_secret("Password again: ") != password:
        raise Refused("The two password entries differ")

    # Outside a request nothing runs follow-up work later, so it is collected and awaited here.
    follow_up: list[tuple] = []

    def defer(func, *args) -> None:
        follow_up.append((func, args))

    async with sessions() as session:
        # Nobody else adds a user until this transaction ends, so of two runs at
        # the same moment the second waits here and then finds the first's user.
        await session.execute(text(f"LOCK TABLE {User.__tablename__} IN SHARE ROW EXCLUSIVE MODE"))
        # Again: someone may have appeared while the operator was typing.
        await _refuse_if_a_user_exists(session)
        user = User(
            email=email,
            password_hash=hash_password(password),
            full_name=name,
            role=GlobalRole.admin,
            is_active=True,
        )
        session.add(user)
        await session.flush()
        # The starter hub is the new system administrator's own act, as if they had made it in the wiki (SR-04).
        await act_for(session, user.id)
        attachments = Attachments(
            session,
            storage=storage,
            defer=defer,
            limits=AttachmentLimits.from_settings(get_settings()),
            now=get_now(),
        )
        pages = Pages(session, attachments=attachments, now=get_now())
        # Creating the starter page commits the session, the user with it.
        await bootstrap_starter_hub(session, user, pages)
        await session.commit()

    for func, args in follow_up:
        try:
            await func(*args)
        except Exception:
            # The user is stored; what failed here is follow-up work only.
            logger.exception("Follow-up work of creating the first system administrator failed")
    return user


async def _refuse_if_a_user_exists(session: AsyncSession) -> None:
    # Every user counts, deactivated ones too.
    if await session.scalar(select(func.count(User.id))):
        raise Refused(
            "A user already exists, so the first system administrator cannot be created. "
            "A system administrator invites further users from the wiki."
        )


def _email_address(answer: str) -> str:
    """The address as it is stored: valid and lowercased."""
    try:
        valid = validate_email(answer.strip(), check_deliverability=False)
    except EmailNotValidError as error:
        raise Refused(f"That is not an email address: {error}") from None
    return valid.normalized.lower()


def _name(answer: str) -> str:
    name = answer.strip()
    if not name:
        raise Refused("A name is required")
    if len(name) > _NAME_MAX_LENGTH:
        raise Refused(f"The name must be at most {_NAME_MAX_LENGTH} characters long")
    return name


class _NoAttachmentFiles:
    """The storage of a command that keeps no attachment file: the starter page has none. So the command needs
    neither the attachment files nor the data keys they are encrypted with (ADR-0026)."""

    async def upload_file(self, path: str, content: bytes) -> None:
        raise RuntimeError("The command keeps no attachment file")

    async def download_file(self, path: str) -> bytes:
        raise RuntimeError("The command reads no attachment file")

    async def delete_file(self, path: str) -> None:
        raise RuntimeError("The command erases no attachment file")


async def _run() -> User:
    # Imported here so that importing this module does not build the application's engine.
    from course_work.database import AsyncSessionLocal, engine

    try:
        return await create_first_system_administrator(AsyncSessionLocal, storage=_NoAttachmentFiles())
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command in this terminal. Returns the process's exit status."""
    parser = argparse.ArgumentParser(
        prog="python -m course_work.first_system_administrator",
        description=(
            "Create the first system administrator. The email address, the name and "
            "the password are asked for in the terminal; there are no arguments."
        ),
    )
    parser.parse_args(argv)

    try:
        user = asyncio.run(_run())
    except Refused as refusal:
        print(f"Refused: {refusal}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.", file=sys.stderr)
        return 1
    print(f"Created the system administrator {user.email}. They can now sign in.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
