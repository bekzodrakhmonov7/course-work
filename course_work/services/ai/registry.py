"""The registry of providers and their models, kept in the database (FR-17, docs/adr/0027).

`read` gives the registry as the module that gives a model works with it: `Provider`s in the order registered, each
access key still encrypted. A system administrator switches a cloud provider off and on in its row.

On the first start with an empty registry the api imports the providers file (`import_at_start`) under the rules of
`providers.check`, each access key read from its key file and kept encrypted with the newest data key, bound to its
provider's name, and each provider switched off before carried over. After that the file is ignored, with a warning
naming it. With no registry and no file the wiki starts all the same: no question is answered until a model is
registered.
"""

import base64
import binascii
import logging
from pathlib import Path

from sqlalchemy import exists, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from course_work.data_keys import DataKeys, NotEncrypted, naming
from course_work.models import RegisteredModel, RegisteredProvider, SwitchedOffProvider

from .providers import Model, Provider, load_providers

logger = logging.getLogger(__name__)

# One api starting at a time imports the file: two at once would both find the registry empty.
_IMPORT_LOCK = text("SELECT pg_advisory_xact_lock(hashtext('wiki: providers file imported'))")


async def read(session: AsyncSession) -> tuple[Provider, ...]:
    """The registered providers with their models, in the order registered; each key encrypted, as kept."""
    rows = await session.scalars(
        select(RegisteredProvider).options(selectinload(RegisteredProvider.models)).order_by(RegisteredProvider.id)
    )
    return tuple(
        Provider(
            name=row.name,
            kind=row.kind,
            address=row.address,
            location=row.location,
            models=tuple(
                Model(
                    model.name,
                    model.purpose,
                    model.dimensions,
                    model.is_default,
                    takes_no_temperature=model.takes_no_temperature,
                    no_thinking=model.no_thinking,
                    limit=model.score_limit,
                )
                for model in row.models
            ),
            encrypted_key=row.access_key_encrypted,
        )
        for row in rows.unique()
    )


async def switched_off(session: AsyncSession) -> frozenset[str]:
    """The names of the providers a system administrator has switched off, as the database holds them now."""
    return frozenset(await session.scalars(select(RegisteredProvider.name).where(~RegisteredProvider.switched_on)))


async def switch(session: AsyncSession, name: str, *, on: bool) -> None:
    """Switch the provider `name` on or off. Committed by the caller."""
    await session.execute(update(RegisteredProvider).where(RegisteredProvider.name == name).values(switched_on=on))


def key_of(provider: Provider, data_keys: DataKeys) -> str | None:
    """The access key of `provider`, decrypted, to build a client with; None for a provider with none."""
    if provider.key is not None or provider.encrypted_key is None:
        return provider.key
    with naming(f'The access key of provider "{provider.name}"'):
        return data_keys.decrypt(_encrypted(provider.encrypted_key), _place_of(provider.name)).decode()


async def import_at_start(sessions: async_sessionmaker, path: Path, data_keys: DataKeys) -> None:
    """Import the providers file at `path` if the registry is empty; otherwise, or with no file, log a warning.
    `ProvidersRefused` for a file that breaks a rule: the api does not start, and nothing is imported."""
    async with sessions() as session:
        await session.execute(_IMPORT_LOCK)
        registered = await session.scalar(select(exists().where(RegisteredProvider.id.is_not(None))))
        if registered:
            if path.exists():
                logger.warning(
                    "The providers file %s is ignored: the providers are registered in the database and changed on "
                    "the administration page (docs/adr/0027). Remove the file to silence this warning.",
                    path,
                )
            return
        if not path.exists():
            logger.warning(
                "No model is registered and there is no providers file %s to import: no question is answered until a "
                "system administrator registers the providers on the administration page.",
                path,
            )
            return
        await import_file(session, path, data_keys)
        await session.commit()
        logger.info("The providers file %s was imported into the registry; from now on it is ignored.", path)


async def import_file(session: AsyncSession, path: Path, data_keys: DataKeys) -> None:
    """Register the providers of the file at `path`, each provider switched off before carried over.
    `ProvidersRefused` for a file that breaks a rule. Committed by the caller."""
    providers = load_providers(path)
    off = frozenset(await session.scalars(select(SwitchedOffProvider.provider)))
    await register(session, providers, data_keys, switched_off=off)


async def register(
    session: AsyncSession,
    providers: tuple[Provider, ...],
    data_keys: DataKeys,
    *,
    switched_off: frozenset[str] = frozenset(),
) -> None:
    """Register `providers` after those registered, in their order, each key encrypted, those named in `switched_off`
    switched off. They are not checked here. Committed by the caller."""
    for provider in providers:
        session.add(
            RegisteredProvider(
                name=provider.name,
                kind=provider.kind,
                address=provider.address,
                location=provider.location,
                access_key_encrypted=(
                    None if provider.key is None else encrypt_key(provider.name, provider.key, data_keys)
                ),
                switched_on=provider.name not in switched_off,
                models=[
                    RegisteredModel(
                        name=model.name,
                        purpose=model.purpose,
                        dimensions=model.dimensions,
                        is_default=model.default,
                        score_limit=model.limit,
                        takes_no_temperature=model.takes_no_temperature,
                        no_thinking=model.no_thinking,
                    )
                    for model in provider.models
                ],
            )
        )
        # One by one, so that the order registered is theirs.
        await session.flush()


def encrypt_key(name: str, key: str, data_keys: DataKeys) -> str:
    """The access key `key` of the provider `name` as the database keeps it: encrypted with the newest data key,
    bound to the provider, in base64."""
    return base64.b64encode(data_keys.encrypt(key.encode(), _place_of(name))).decode()


async def re_encrypt_keys(session: AsyncSession, data_keys: DataKeys) -> int:
    """Re-encrypt to the newest data key every access key not already under it; how many were. Committed here.

    Raises the `ItemRefused` of the first key that cannot be read, naming its provider."""
    done = 0
    for row in await session.scalars(
        select(RegisteredProvider).where(RegisteredProvider.access_key_encrypted.is_not(None)).with_for_update()
    ):
        with naming(f'The access key of provider "{row.name}"'):
            encrypted = data_keys.re_encrypted(_encrypted(row.access_key_encrypted), _place_of(row.name))
        if encrypted is not None:
            row.access_key_encrypted = base64.b64encode(encrypted).decode()
            done += 1
    await session.commit()
    return done


async def key_numbers(session: AsyncSession, data_keys: DataKeys) -> set[int]:
    """The numbers of the data keys the access keys are encrypted with, as each names its own; none is decrypted."""
    numbers = set()
    for name, kept in await session.execute(
        select(RegisteredProvider.name, RegisteredProvider.access_key_encrypted).where(
            RegisteredProvider.access_key_encrypted.is_not(None)
        )
    ):
        with naming(f'The access key of provider "{name}"'):
            numbers.add(data_keys.number_of(_encrypted(kept)))
    return numbers


def _place_of(name: str) -> str:
    """The place a provider's access key is encrypted for: its provider, whose name never changes."""
    return f"access key of provider {name}"


def _encrypted(kept: str) -> bytes:
    try:
        return base64.b64decode(kept, validate=True)
    except (binascii.Error, ValueError):
        raise NotEncrypted("The data is not in the format the data keys write.") from None
