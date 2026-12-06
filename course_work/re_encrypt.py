"""The command that re-encrypts the stored data to the newest data key (ADR-0026).

After the operator added a data key (`make data-key`) and restarted the wiki, so that new data is written under it,
they run it in the api's container, as the reset-authenticator command:

    docker compose ... exec api python -m course_work.re_encrypt

Every attachment file and every authenticator secret not already under the newest key is re-encrypted to it, each
written whole, so a run stopped halfway is simply run again. It ends by naming the key numbers nothing uses any more,
which the operator may then delete from the data-keys file, and records the security event "stored data
re-encrypted", the operator's.

What a key in the file no longer decrypts, or what was not encrypted by the wiki, stops it with the item named; what
was re-encrypted before stays so.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work import security_events
from course_work.data_keys import DataKeys, DecryptionRefused
from course_work.security_events import EventType
from course_work.services.storage import FileStorage
from course_work.services.two_step_sign_in import re_encrypt_secrets


class Refused(Exception):
    """The command stopped at an item it cannot read; the message names it."""


@dataclass(frozen=True)
class ReEncrypted:
    """What a run did: the newest key's number, how many items it re-encrypted to it, and the key numbers in the file
    nothing uses any more."""

    key_number: int
    attachment_files: int
    authenticator_secrets: int
    unused: list[int]


async def re_encrypt(
    sessions: async_sessionmaker[AsyncSession], *, storage: FileStorage, data_keys: DataKeys
) -> ReEncrypted:
    """Re-encrypt every attachment file in `storage` and every authenticator secret to the newest of `data_keys`, and
    record it. Raises `Refused` at the first item that cannot be decrypted."""
    try:
        attachment_files = await storage.re_encrypt()
        async with sessions() as session:
            authenticator_secrets = await re_encrypt_secrets(session, data_keys)
    except DecryptionRefused as refusal:
        raise Refused(str(refusal)) from None
    done = ReEncrypted(
        key_number=data_keys.newest,
        attachment_files=attachment_files,
        authenticator_secrets=authenticator_secrets,
        # Everything stored is now under the newest key.
        unused=[number for number in data_keys.numbers if number != data_keys.newest],
    )
    async with sessions() as session:
        await security_events.record(
            session,
            EventType.stored_data_re_encrypted,
            by_operator=True,
            details={
                "key_number": done.key_number,
                "attachment_files": done.attachment_files,
                "authenticator_secrets": done.authenticator_secrets,
            },
        )
        await session.commit()
    return done


async def _run() -> ReEncrypted:
    # Imported here so that importing this module does not build the application's engine.
    from course_work.config import get_settings
    from course_work.database import AsyncSessionLocal, engine
    from course_work.services.storage import get_storage_service

    try:
        return await re_encrypt(
            AsyncSessionLocal, storage=get_storage_service(), data_keys=get_settings().required_data_keys()
        )
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command in this terminal. Returns the process's exit status."""
    argparse.ArgumentParser(
        prog="python -m course_work.re_encrypt",
        description=(
            "Re-encrypt every attachment file and every authenticator secret to the newest data key, "
            "and name the data keys nothing uses any more."
        ),
    ).parse_args(argv)

    try:
        done = asyncio.run(_run())
    except Refused as refusal:
        print(
            f"Stopped: {refusal}. What was re-encrypted before stays so; once the item can be read, run the command "
            "again.",
            file=sys.stderr,
        )
        return 1
    unused = ", ".join(str(number) for number in done.unused)
    print(
        f"Re-encrypted to data key {done.key_number}: {done.attachment_files} attachment files and "
        f"{done.authenticator_secrets} authenticator secrets. "
        + (f"Nothing uses data keys {unused} any more: they may be deleted." if unused else "No other data key is in the file.")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
