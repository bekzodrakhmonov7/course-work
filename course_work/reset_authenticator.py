"""The command that resets a user's authenticator.

For the only system administrator who lost both the device and the recovery
codes: nobody else can reset theirs, and they cannot reset their own. Whoever
has access to the server runs it there:

    uv run python -m course_work.reset_authenticator olga@example.com

It does what a system administrator's reset does (ADR-0010), for the user with
that email address whatever their global role: the authenticator, the recovery
codes and the remembered browsers are removed, and the user is emailed. Access
to the server is the authority; it asks for nothing more.

For an unknown address, or a user without an authenticator, it changes nothing
and says so.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.models import User
from course_work.data_keys import DataKeys
from course_work.services.mail import Mailer
from course_work.services.two_step_sign_in import NoAuthenticator, TwoStepSignIn

class Refused(Exception):
    """The command reset nothing; the message says why."""


async def reset_authenticator(
    sessions: async_sessionmaker[AsyncSession],
    email: str,
    *,
    mailer: Mailer,
    wiki_name: str,
    data_keys: DataKeys,
) -> str:
    """Reset the authenticator of the user with this email address; the address as the wiki stores it.

    The user has been emailed when this returns, unless the mail server refused,
    which is logged. Raises `Refused`, having changed nothing, when no user has
    the address or the user has no authenticator.
    """
    # Outside a request nothing runs follow-up work later, so it is collected and awaited here.
    follow_up: list[tuple] = []

    def defer(func, *args) -> None:
        follow_up.append((func, args))

    async with sessions() as session:
        user = await session.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise Refused(f"No user has the email address {email.strip()}")
        stored_email = user.email
        two_step_sign_in = TwoStepSignIn(
            session,
            mailer=mailer,
            wiki_name=wiki_name,
            now=lambda: datetime.now(UTC),
            defer=defer,
            data_keys=data_keys,
        )
        try:
            await two_step_sign_in.reset(user, by=None)
        except NoAuthenticator:
            raise Refused(f"{stored_email} has no authenticator set up") from None

    for func, args in follow_up:
        await func(*args)
    return stored_email


async def _run(email: str) -> str:
    # Imported here so that importing this module does not build the application's engine.
    from course_work.config import get_settings
    from course_work.database import AsyncSessionLocal, engine
    from course_work.services.mail import SmtpMailer
    from course_work.services.mail_settings import mail_server

    try:
        settings = get_settings()
        data_keys = settings.required_data_keys()
        async with AsyncSessionLocal() as session:
            server = await mail_server(session, data_keys)
        return await reset_authenticator(
            AsyncSessionLocal,
            email,
            mailer=SmtpMailer(server),
            wiki_name=settings.app_name,
            data_keys=data_keys,
        )
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command in this terminal. Returns the process's exit status."""
    parser = argparse.ArgumentParser(
        prog="python -m course_work.reset_authenticator",
        description=(
            "Reset the authenticator of the user with this email address: the authenticator, "
            "the recovery codes and the remembered browsers are removed, and the user is emailed."
        ),
    )
    parser.add_argument("email", help="the email address of the user")
    email = parser.parse_args(argv).email

    try:
        stored_email = asyncio.run(_run(email))
    except Refused as refusal:
        print(f"Nothing was changed: {refusal}.", file=sys.stderr)
        return 1
    print(
        f"Reset the authenticator of {stored_email}: the authenticator, the recovery codes and "
        "the remembered browsers are removed, and an email tells them so."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
