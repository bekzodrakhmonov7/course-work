"""A wiki-wide setting: a group of values for the whole wiki, kept in a table of one row, that a system administrator
sets (GLOSSARY "Wiki-wide setting").

Until one is set, each value is its default. A value is an integer, a string, a boolean, a choice (a value of an
enumeration) or a secret. A secret is stored encrypted with the newest data key, bound to its table and column
(ADR-0026), and is never read back by `get`: `get` says only whether one is set, `secret` decrypts it for the code that
uses it. Setting values is recorded as a security event naming the old and new value of each one changed, a secret
only as "set" or "not set".
"""

import base64
import binascii
from dataclasses import dataclass
from enum import Enum
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.data_keys import DataKeys, NotEncrypted, naming
from course_work.models import Base, User
from course_work.security_events import EventType

_ID = 1

# A value of a setting that is not a secret.
Value = int | str | bool | Enum | None


class Secret:
    """The default of a secret: not set."""

    def __repr__(self) -> str:
        return "SECRET"


SECRET = Secret()

# How a secret shows in a security event.
SET, NOT_SET = "set", "not set"


@dataclass(frozen=True)
class WikiWideSetting:
    """One group of settings: its table, the default of each of its columns (`SECRET` for a secret), and the security
    event that records a change."""

    model: type[Base]
    defaults: dict[str, Value | Secret]
    event_type: EventType

    @property
    def secrets(self) -> tuple[str, ...]:
        return tuple(name for name, default in self.defaults.items() if isinstance(default, Secret))

    async def _stored(self, session: AsyncSession) -> dict[str, Any]:
        """The columns as stored, a secret encrypted; the defaults, secrets unset, while the row is missing."""
        row = (
            await session.execute(
                select(*(getattr(self.model, name) for name in self.defaults)).where(self.model.id == _ID)
            )
        ).first()
        if row is None:
            return {name: None if isinstance(default, Secret) else default for name, default in self.defaults.items()}
        return dict(row._mapping)

    async def get(self, session: AsyncSession) -> dict[str, Any]:
        """The values in force: what a system administrator set, or the defaults until one does. A secret is given as
        whether it is set, never its value."""
        stored = await self._stored(session)
        return {name: stored[name] is not None if name in self.secrets else stored[name] for name in self.defaults}

    async def secret(self, session: AsyncSession, name: str, data_keys: DataKeys) -> str | None:
        """The secret `name` decrypted, or None while it is not set. Raises the `ItemRefused` that names it when the
        data keys do not decrypt it."""
        kept = (await self._stored(session))[name]
        if kept is None:
            return None
        with naming(self._item(name)):
            return data_keys.decrypt(_encrypted(kept), self._place(name)).decode()

    async def set(
        self, session: AsyncSession, values: dict[str, Any], *, by: User, data_keys: DataKeys | None = None
    ) -> None:
        """Set the values given and record the change as done by `by`; those not given stay. Commits.

        A secret is given as its value to set, or None to clear it; it needs `data_keys`. The caller has checked that
        `by` is a system administrator and that the values are within their bounds.
        """
        unknown = set(values) - set(self.defaults)
        if unknown:
            raise ValueError(f"not settings of {self.model.__tablename__}: {sorted(unknown)}")
        # One change at a time, so that each event names what was there before it.
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"wiki: {self.model.__tablename__}"))))
        before = await self._stored(session)
        stored: dict[str, Any] = {}
        details: dict[str, Any] = {}
        for name, value in values.items():
            if name in self.secrets:
                if value is not None:
                    if data_keys is None:
                        raise ValueError("a secret is set with the data keys")
                    value = _kept(data_keys.encrypt(value.encode(), self._place(name)))
                details[f"{name}_before"] = SET if before[name] is not None else NOT_SET
                details[f"{name}_after"] = SET if value is not None else NOT_SET
            elif value != before[name]:
                details[f"{name}_before"] = before[name]
                details[f"{name}_after"] = value
            stored[name] = value
        if stored:
            await session.execute(
                insert(self.model)
                .values(id=_ID, **{**before, **stored})
                .on_conflict_do_update(index_elements=[self.model.id], set_=stored)
            )
        await security_events.record(session, self.event_type, actor=by, details=details)
        await session.commit()

    async def re_encrypt(self, session: AsyncSession, data_keys: DataKeys) -> int:
        """Re-encrypt every secret of the group not already under the newest data key; how many were. Commits.

        Raises the `ItemRefused` of a secret that cannot be read, naming it.
        """
        if not self.secrets:
            return 0
        row = await session.scalar(select(self.model).where(self.model.id == _ID).with_for_update())
        done = 0
        for name in self.secrets if row is not None else ():
            kept = getattr(row, name)
            if kept is None:
                continue
            with naming(self._item(name)):
                encrypted = data_keys.re_encrypted(_encrypted(kept), self._place(name))
            if encrypted is not None:
                setattr(row, name, _kept(encrypted))
                done += 1
        await session.commit()
        return done

    async def key_numbers(self, session: AsyncSession, data_keys: DataKeys) -> "set[int]":
        """The numbers of the data keys the secrets of the group are encrypted with; none is decrypted.

        Raises the `ItemRefused` of a secret not encrypted by the wiki, naming it.
        """
        if not self.secrets:
            return set()
        stored = await self._stored(session)
        numbers = set()
        for name in self.secrets:
            if stored[name] is not None:
                with naming(self._item(name)):
                    numbers.add(data_keys.number_of(_encrypted(stored[name])))
        return numbers

    def _place(self, name: str) -> str:
        """The place a secret is encrypted for: its table and column, so that it is never read as another."""
        return f"wiki-wide setting {self.model.__tablename__}.{name}"

    def _item(self, name: str) -> str:
        return f"The wiki-wide setting {self.model.__tablename__}.{name}"


def _kept(encrypted: bytes) -> str:
    """An encrypted secret as the database keeps it: in base64."""
    return base64.b64encode(encrypted).decode()


def _encrypted(kept: str) -> bytes:
    try:
        return base64.b64decode(kept, validate=True)
    except (binascii.Error, ValueError):
        raise NotEncrypted("The data is not in the format the data keys write.") from None
