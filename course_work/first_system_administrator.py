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

from course_work.bootstrap import bootstrap_starter_hub
from course_work.config import get_settings
from course_work.deps import get_now
from course_work.models import GlobalRole, User
from course_work.password_rule import PasswordRefused, check_password
from course_work.security import hash_password
from course_work.services.attachments import AttachmentLimits, Attachments, Storage
from course_work.services.pages import Pages
from course_work.services.search_index import SearchIndex

logger = logging.getLogger(__name__)

_NAME_MAX_LENGTH = 200


class Refused(Exception):
    """The command did not create the first system administrator; the message says why."""


async def create_first_system_administrator(
    sessions: async_sessionmaker[AsyncSession],
    *,
    search_index: SearchIndex,
    storage: Storage,
    ask: Callable[[str], str] = input,
    ask_secret: Callable[[str], str] = getpass.getpass,
) -> User:
    """Ask for an email address, a name and a password, and create the first system administrator.

    `ask(prompt)` returns a line typed with echo, `ask_secret(prompt)` one typed
    without; the password is only ever asked through `ask_secret`. Raises
    `Refused`, having stored nothing, when a user already exists or an answer
    is not acceptable. The starter hub and its page are created for the new
    user, and the page is in the search index when this returns.
    """
    async with sessions() as session:
        await _refuse_if_a_user_exists(session)

    email = _email_address(ask("Email address: "))
    name = _name(ask("Name: "))
    password = ask_secret("Password: ")
    try:
        check_password(password, email=email, name=name)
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
        attachments = Attachments(
            session,
            search_index=search_index,
            storage=storage,
            defer=defer,
            limits=AttachmentLimits.from_settings(get_settings()),
        )
        pages = Pages(
            session, search_index=search_index, attachments=attachments, defer=defer, now=get_now()
        )
        # Creating the starter page commits the session, the user with it.
        await bootstrap_starter_hub(session, user, pages)
        await session.commit()

    for func, args in follow_up:
        try:
            await func(*args)
        except Exception:
            # The user is stored; an index that could not be updated is rebuilt later.
            logger.exception("The starter page could not be added to the search index")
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


async def _run() -> User:
    # Imported here so that importing this module does not build the application's engine.
    from course_work.database import AsyncSessionLocal, engine
    from course_work.services.ai.factory import get_embedding
    from course_work.services.search_index import DoclingExtractor
    from course_work.services.storage import get_storage_service

    storage = get_storage_service()
    search_index = SearchIndex(
        session_factory=AsyncSessionLocal,
        extractor=DoclingExtractor(),
        embeddings=get_embedding,
        storage=storage,
    )
    try:
        return await create_first_system_administrator(
            AsyncSessionLocal, search_index=search_index, storage=storage
        )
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
