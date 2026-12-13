"""The command that re-encrypts the stored data to the newest data key (ADR-0026).

After the operator added a data key (`make data-key`) and restarted the wiki, so that new data is written under it,
they run it in the api's container, as the reset-authenticator command:

    docker compose ... exec api python -m course_work.re_encrypt

Every attachment file, every authenticator secret, every provider's access key and every secret of a wiki-wide setting
not already under the newest key is re-encrypted to it, each written whole, so a run stopped halfway is simply run again. It ends by naming the key numbers nothing uses any more,
which the operator may then delete from the data-keys file, and records the security event "stored data
re-encrypted", the operator's.

What a key in the file no longer decrypts, or what was not encrypted by the wiki, stops it with the item named; what
was re-encrypted before stays so.

With `--check` it changes nothing and records nothing: it reads only the key number each attachment file, each
authenticator secret, each access key and each secret of a wiki-wide setting names, and names those the data-keys file does not hold.
`make restore` runs it once the backup is in place, as the data keys of the installation the backup came from are needed to read it.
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
from course_work.services.ai import registry
from course_work.services.mail_settings import MAIL_SETTINGS
from course_work.services.storage import FileStorage
from course_work.services.two_step_sign_in import re_encrypt_secrets, secret_key_numbers
from course_work.services.wiki_wide_settings import WikiWideSetting

# Every wiki-wide setting that holds a secret (a mail password, ...): each group adds itself here.
SETTINGS_WITH_SECRETS: tuple[WikiWideSetting, ...] = (
    MAIL_SETTINGS,
)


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
    # The providers' access keys.
    access_keys: int = 0
    # The secrets of wiki-wide settings.
    setting_secrets: int = 0


async def re_encrypt(
    sessions: async_sessionmaker[AsyncSession],
    *,
    storage: FileStorage,
    data_keys: DataKeys,
    settings: Sequence[WikiWideSetting] = SETTINGS_WITH_SECRETS,
) -> ReEncrypted:
    """Re-encrypt every attachment file in `storage`, every authenticator secret, every provider's access key and every
    secret of `settings` to the
    newest of `data_keys`, and record it. Raises `Refused` at the first item that cannot be decrypted."""
    try:
        attachment_files = await storage.re_encrypt()
        async with sessions() as session:
            authenticator_secrets = await re_encrypt_secrets(session, data_keys)
            access_keys = await registry.re_encrypt_keys(session, data_keys)
            setting_secrets = 0
            for setting in settings:
                setting_secrets += await setting.re_encrypt(session, data_keys)
    except DecryptionRefused as refusal:
        raise Refused(str(refusal)) from None
    done = ReEncrypted(
        key_number=data_keys.newest,
        attachment_files=attachment_files,
        authenticator_secrets=authenticator_secrets,
        access_keys=access_keys,
        setting_secrets=setting_secrets,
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
                "access_keys": done.access_keys,
                "setting_secrets": done.setting_secrets,
            },
        )
        await session.commit()
    return done


async def missing_keys(
    sessions: async_sessionmaker[AsyncSession],
    *,
    storage: FileStorage,
    data_keys: DataKeys,
    settings: Sequence[WikiWideSetting] = SETTINGS_WITH_SECRETS,
) -> list[int]:
    """The numbers of the data keys some attachment file in `storage`, some authenticator secret or some secret of
    `settings` is encrypted with that `data_keys` does not hold, lowest first. Raises `Refused` at the first item not
    encrypted by the wiki."""
    try:
        numbers = await storage.key_numbers()
        async with sessions() as session:
            numbers |= await secret_key_numbers(session, data_keys)
            numbers |= await registry.key_numbers(session, data_keys)
            for setting in settings:
                numbers |= await setting.key_numbers(session, data_keys)
    except DecryptionRefused as refusal:
        raise Refused(str(refusal)) from None
    return sorted(numbers - set(data_keys.numbers))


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


async def _check() -> list[int]:
    from course_work.config import get_settings
    from course_work.database import AsyncSessionLocal, engine
    from course_work.services.storage import get_storage_service

    try:
        return await missing_keys(
            AsyncSessionLocal, storage=get_storage_service(), data_keys=get_settings().required_data_keys()
        )
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command in this terminal. Returns the process's exit status."""
    parser = argparse.ArgumentParser(
        prog="python -m course_work.re_encrypt",
        description=(
            "Re-encrypt every attachment file, every authenticator secret, every provider's access key and every secret of a "
            "wiki-wide setting to the newest data key, "
            "and name the data keys nothing uses any more."
        ),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="change nothing: name the data keys the stored data needs that the data-keys file does not hold",
    )
    if parser.parse_args(argv).check:
        return _report_check()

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
        f"Re-encrypted to data key {done.key_number}: {done.attachment_files} attachment files, "
        f"{done.authenticator_secrets} authenticator secrets, {done.access_keys} access keys of providers and "
        f"{done.setting_secrets} secrets of wiki-wide settings. "
        + (f"Nothing uses data keys {unused} any more: they may be deleted." if unused else "No other data key is in the file.")
    )
    return 0


def _report_check() -> int:
    try:
        missing = asyncio.run(_check())
    except Refused as refusal:
        print(f"Stopped: {refusal}.", file=sys.stderr)
        return 1
    if not missing:
        print("Checked: the data-keys file holds every data key the stored data needs.")
        return 0
    keys, them = ("data keys", "them") if len(missing) > 1 else ("data key", "it")
    numbers = ", ".join(str(number) for number in missing)
    print(
        f"The stored data needs {keys} {numbers}, which the data-keys file does not hold: the attachment files, "
        f"the authenticators, the access keys of providers and the secrets of wiki-wide settings under {them} cannot be read. Put {them} into secrets/data_keys (after a restore, the "
        "data keys of the installation the backup came from), then restart the api and the worker, and check again.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
