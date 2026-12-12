"""A wiki-wide setting holds an integer, a string, a boolean, a choice or a secret (GLOSSARY "Wiki-wide setting"): each
is its default until a system administrator sets it, and each change is a security event naming the old and new value.
A secret is stored encrypted with the newest data key, bound to its place, is never read back, only as set or not, and
is re-encrypted by the re-encrypt command (ADR-0026).

No group of settings of the wiki holds every kind yet, so these tests set up a group of their own: a table made in the
test's database under the api's account, as a migration makes one, with the security event of the link lifetimes
given its details. The groups of the wiki are tested over the HTTP API, each in its own file.
"""

import base64
import os

import pytest
from sqlalchemy import Boolean, Enum, Integer, String, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from course_work import security_events as module
from course_work.data_keys import DataKeys, ItemRefused
from course_work.models import TwoStepSignInRequirement as Mode
from course_work.models import User
from course_work.re_encrypt import ReEncrypted, missing_keys, re_encrypt
from course_work.security_events import EventType, changed
from course_work.services.storage import FileStorage
from course_work.services.wiki_wide_settings import SECRET, WikiWideSetting
from tests.accounts import sessions_as
from tests.api import add_first_system_administrator, security_events
from tests.data_keys import key_line


class _Base(DeclarativeBase):
    pass


class _OfAnyType(_Base):
    __tablename__ = "settings_of_any_type"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    count: Mapped[int] = mapped_column(Integer)
    words: Mapped[str] = mapped_column(String(100))
    switched: Mapped[bool] = mapped_column(Boolean)
    mode: Mapped[Mode] = mapped_column(Enum(Mode, native_enum=False, length=16))
    password: Mapped[str | None] = mapped_column(String(500))


EVENT = EventType.link_lifetimes_set
SETTING = WikiWideSetting(
    _OfAnyType,
    {"count": 5, "words": "hello", "switched": False, "mode": Mode.optional, "password": SECRET},
    EVENT,
)
DEFAULTS = {"count": 5, "words": "hello", "switched": False, "mode": Mode.optional, "password": False}


def _keys(*lines: str) -> DataKeys:
    return DataKeys.parse("\n".join(lines))


KEY_1 = _keys(os.environ["WIKI_DATA_KEYS"])


@pytest.fixture
async def api(client, monkeypatch):
    """The api's sessions over a database that holds the group's table; the wiki has a system administrator."""
    async with client.sessions() as session:
        await session.run_sync(lambda sync: _Base.metadata.create_all(sync.connection()))
        await session.execute(text("GRANT SELECT, INSERT, UPDATE ON settings_of_any_type TO wiki_api"))
        await session.commit()
    monkeypatch.setitem(
        module.DETAILS, EVENT, changed(count=int, words=module.Name, switched=bool, mode=Mode, password=module.Name)
    )
    await add_first_system_administrator(client, "root@example.com")
    return sessions_as(client.sessions, "api")


async def _root(session) -> User:
    return (await session.execute(select(User).where(User.email == "root@example.com"))).scalar_one()


async def _set(api, values, data_keys=KEY_1) -> None:
    async with api() as session:
        await SETTING.set(session, values, by=await _root(session), data_keys=data_keys)


async def _get(api) -> dict:
    async with api() as session:
        return await SETTING.get(session)


async def _secret(api, data_keys=KEY_1) -> str | None:
    async with api() as session:
        return await SETTING.secret(session, "password", data_keys)


async def test_each_value_is_its_default_until_set_and_then_what_was_set(api):
    assert await _get(api) == DEFAULTS
    assert await _secret(api) is None

    await _set(api, {"words": "goodbye", "switched": True, "mode": Mode.required})

    assert await _get(api) == {**DEFAULTS, "words": "goodbye", "switched": True, "mode": Mode.required}

    await _set(api, {"count": 7})

    assert await _get(api) == {"count": 7, "words": "goodbye", "switched": True, "mode": Mode.required, "password": False}


async def test_a_secret_is_read_back_only_as_set_and_decrypted_only_for_the_code_that_uses_it(api, client):
    await _set(api, {"password": "hunter22"})

    assert (await _get(api))["password"] is True
    assert await _secret(api) == "hunter22"
    async with client.sessions() as session:
        kept = (await session.execute(text("SELECT password FROM settings_of_any_type"))).scalar_one()
    assert "hunter22" not in kept and b"hunter22" not in base64.b64decode(kept)
    assert KEY_1.number_of(base64.b64decode(kept)) == 1

    await _set(api, {"password": None})

    assert (await _get(api))["password"] is False
    assert await _secret(api) is None


async def test_a_secret_moved_to_another_place_is_not_read(api, client):
    await _set(api, {"password": "hunter22"})
    async with client.sessions() as session:
        await session.execute(text("UPDATE settings_of_any_type SET words = password"))
        await session.commit()

    async with api() as session:
        with pytest.raises(ItemRefused, match="settings_of_any_type.words"):
            # Read as the secret of another column, it does not authenticate.
            other = WikiWideSetting(_OfAnyType, {**SETTING.defaults, "words": SECRET}, EVENT)
            await other.secret(session, "words", KEY_1)


async def test_a_change_is_a_security_event_naming_the_old_and_new_value_of_each_changed_and_never_a_secret(
    api, client
):
    await _set(api, {"count": 5, "words": "goodbye", "switched": True, "mode": Mode.required, "password": "hunter22"})
    await _set(api, {"password": "hunter23", "switched": False})

    second, first = await security_events(client, type=EVENT.value)
    assert first["actor"]["email"] == "root@example.com"
    assert first["details"] == {
        "words_before": "hello",
        "words_after": "goodbye",
        "switched_before": False,
        "switched_after": True,
        "mode_before": "optional",
        "mode_after": "required",
        "password_before": "not set",
        "password_after": "set",
    }
    assert second["details"] == {
        "switched_before": True,
        "switched_after": False,
        "password_before": "set",
        "password_after": "set",
    }


async def test_the_re_encrypt_command_moves_a_secret_to_the_newest_key_and_the_check_names_its_key(
    api, client, tmp_path
):
    await _set(api, {"password": "hunter22"})
    key_2 = key_line(2)
    both, newest_only = _keys(os.environ["WIKI_DATA_KEYS"], key_2), _keys(key_2)
    storage = FileStorage(tmp_path, both)

    assert await missing_keys(api, storage=storage, data_keys=newest_only, settings=[SETTING]) == [1]
    done = await re_encrypt(api, storage=storage, data_keys=both, settings=[SETTING])

    assert done == ReEncrypted(key_number=2, attachment_files=0, authenticator_secrets=0, access_keys=0, setting_secrets=1, unused=[1])
    assert await missing_keys(api, storage=storage, data_keys=newest_only, settings=[SETTING]) == []
    assert await _secret(api, newest_only) == "hunter22"
