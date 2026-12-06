"""A secret is read from its file when one is given, and from the environment otherwise (SR-10).

The secrets are the data keys, each database account's address with its password and the mail server's password.
Each has a setting of its own name ending in `_FILE` that names the file. tests/conftest.py fixes the secrets in the
environment, as development's `.env` does.
"""

import base64
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from course_work.config import SECRET_SETTINGS, DataKeysUnusable, SecretFileUnreadable, Settings
from course_work.data_keys import DataKeys
from course_work.database import ENGINE_OPTIONS, UnboundAccount, refuse_an_unbound_account
from tests.accounts import url_as
from tests.data_keys import key_line, new_key

ROOT = Path(__file__).resolve().parent.parent


def _file(folder: Path, name: str, content: str) -> Path:
    path = folder / name
    path.write_text(content, encoding="utf-8")
    return path


def test_the_data_keys_are_read_from_their_file_and_the_newest_writes(tmp_path):
    older, newest = key_line(1), key_line(2)

    settings = Settings(_env_file=None, data_keys_file=_file(tmp_path, "data_keys", f"\n{older}\r\n{newest}\n\n"))

    keys = settings.required_data_keys()
    encrypted = keys.encrypt(b"what is kept", "a place")
    # Read with the newest key alone: it is the one written with.
    assert DataKeys.parse(newest).decrypt(encrypted, "a place") == b"what is kept"
    # What the older key wrote is still read.
    assert keys.decrypt(DataKeys.parse(older).encrypt(b"kept before", "a place"), "a place") == b"kept before"


@pytest.mark.parametrize(
    "content",
    [
        "{key}",
        "1 {key} 2",
        "one {key}",
        "0 {key}",
        "-1 {key}",
        "1 {key}!",
        "1 {short}",
        "1 {key}\n1 {other}",
    ],
    ids=["no-number", "three-parts", "not-a-number", "zero", "negative", "not-base64", "wrong-length", "repeated-number"],
)
def test_data_keys_that_are_malformed_are_refused_by_the_files_name_without_its_content(tmp_path, content):
    key, other, short = new_key(), new_key(), base64.b64encode(os.urandom(16)).decode()
    file = _file(tmp_path, "data_keys", content.format(key=key, other=other, short=short) + "\n")

    with pytest.raises(DataKeysUnusable) as refused:
        Settings(_env_file=None, data_keys_file=file)

    assert str(file) in str(refused.value)
    assert "WIKI_DATA_KEYS_FILE" in str(refused.value)
    for shown in (key, other, short):
        assert shown[:8] not in str(refused.value)


def test_without_data_keys_the_wiki_is_refused_naming_both_settings_that_give_them(monkeypatch):
    monkeypatch.delenv("WIKI_DATA_KEYS", raising=False)

    with pytest.raises(DataKeysUnusable) as refused:
        Settings(_env_file=None).required_data_keys()

    assert "WIKI_DATA_KEYS_FILE" in str(refused.value)
    assert "WIKI_DATA_KEYS " in str(refused.value)


def test_data_keys_from_the_environment_that_are_malformed_are_refused_by_the_settings_name_without_them(monkeypatch):
    short = base64.b64encode(os.urandom(16)).decode()
    monkeypatch.setenv("WIKI_DATA_KEYS", f"1 {short}")

    with pytest.raises(DataKeysUnusable) as refused:
        Settings(_env_file=None)

    assert "WIKI_DATA_KEYS" in str(refused.value)
    assert short[:8] not in str(refused.value)


def test_the_wikis_old_secret_is_no_setting_any_more():
    assert not [name for name in Settings.model_fields if "jwt" in name or "secret_key" in name]


def test_every_secret_can_be_given_as_a_file(tmp_path):
    assert set(SECRET_SETTINGS) == {
        "data_keys",
        "database_url",
        "worker_database_url",
        "expirer_database_url",
        "owner_database_url",
        "superuser_database_url",
        "smtp_password",
    }
    keys = key_line(1)
    files = {"data_keys_file": _file(tmp_path, "data_keys", keys + "\n")}
    for account in ("api", "worker", "expirer", "owner", "superuser"):
        name = "database_url_file" if account == "api" else f"{account}_database_url_file"
        files[name] = _file(tmp_path, account, f"postgresql://{account}:pw-of-{account}@database:5432/wiki\n")
    files["smtp_password_file"] = _file(tmp_path, "mail", "mail password\n")

    settings = Settings(_env_file=None, **files)

    assert settings.data_keys == keys
    assert settings.smtp_password == "mail password"
    # What the commands that make the accounts, migrate and create the first system administrator read.
    for account in ("api", "worker", "expirer", "owner", "superuser"):
        assert settings.url_of(account) == f"postgresql+asyncpg://{account}:pw-of-{account}@database:5432/wiki"


def test_a_secret_file_is_named_by_a_setting_ending_in_file(tmp_path, monkeypatch):
    keys = key_line(1)
    monkeypatch.setenv("WIKI_DATA_KEYS_FILE", str(_file(tmp_path, "data_keys", keys)))
    monkeypatch.setenv("WIKI_WORKER_DATABASE_URL_FILE", str(_file(tmp_path, "worker", "postgresql://w:pw@database/wiki")))
    # In the production project no secret is in a container's environment.
    monkeypatch.delenv("WIKI_DATA_KEYS")

    settings = Settings(_env_file=None)

    assert settings.data_keys == keys
    assert settings.url_of("worker") == "postgresql+asyncpg://w:pw@database/wiki"


def test_with_no_file_given_the_secrets_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("WIKI_SMTP_PASSWORD", "from the environment")

    settings = Settings(_env_file=None)

    assert settings.data_keys == os.environ["WIKI_DATA_KEYS"]
    assert settings.url_of("owner") == os.environ["WIKI_OWNER_DATABASE_URL"]
    assert settings.smtp_password == "from the environment"


def test_with_no_file_given_the_secrets_are_read_from_the_environment_file(tmp_path, monkeypatch):
    keys = key_line(1)
    monkeypatch.delenv("WIKI_DATA_KEYS")

    settings = Settings(_env_file=_file(tmp_path, ".env", f"WIKI_DATA_KEYS={keys}\n"))

    assert settings.data_keys == keys


@pytest.mark.parametrize("setting", sorted(["data_keys", "database_url", "owner_database_url", "smtp_password"]))
def test_a_missing_secret_file_is_refused_by_its_name(tmp_path, setting):
    missing = tmp_path / "not-there"

    with pytest.raises(SecretFileUnreadable) as refused:
        Settings(_env_file=None, **{f"{setting}_file": missing})

    assert str(missing) in str(refused.value)
    assert f"WIKI_{setting.upper()}_FILE" in str(refused.value)


def test_a_secret_file_that_cannot_be_read_is_refused_by_its_name_without_its_content(tmp_path):
    # A folder where the file should be, and bytes that are no text.
    folder = tmp_path / "a-folder"
    folder.mkdir()
    no_text = tmp_path / "no-text"
    no_text.write_bytes(b"\xff\xfe-not-to-be-shown-\xff")

    for unreadable in (folder, no_text):
        with pytest.raises(SecretFileUnreadable) as refused:
            Settings(_env_file=None, data_keys_file=unreadable)
        assert str(unreadable) in str(refused.value)
        assert "not-to-be-shown" not in str(refused.value)


@pytest.mark.parametrize("setting", sorted(set(SECRET_SETTINGS) - {"smtp_password"}))
@pytest.mark.parametrize("content", ["", " \r\n\n"], ids=["empty", "whitespace"])
def test_an_empty_secret_file_is_refused_by_its_name(tmp_path, setting, content):
    empty = _file(tmp_path, "empty", content)

    with pytest.raises(SecretFileUnreadable) as refused:
        Settings(_env_file=None, **{f"{setting}_file": empty})

    assert str(empty) in str(refused.value)
    assert f"WIKI_{setting.upper()}_FILE" in str(refused.value)
    assert "is empty" in str(refused.value)


def test_the_mail_servers_password_file_may_be_empty(tmp_path):
    # As `make secrets` writes it: a mail server that asks for no password.
    settings = Settings(_env_file=None, smtp_password_file=_file(tmp_path, "smtp_password", ""))

    assert settings.smtp_password == ""


async def test_the_owners_and_the_superusers_account_read_from_a_file_are_refused_as_a_running_parts(sessions, tmp_path):
    database = sessions.kw["bind"].url
    superuser = database.set(username="postgres", password="postgres")
    addresses = {
        "api": url_as(database, "api"),
        "owner": url_as(database, "owner"),
        "superuser": superuser,
    }
    refusals = {}
    for name, address in addresses.items():
        settings = Settings(
            _env_file=None,
            database_url_file=_file(tmp_path, name, address.render_as_string(hide_password=False) + "\n"),
        )
        engine = create_async_engine(settings.url_of("api"), **ENGINE_OPTIONS)
        try:
            await refuse_an_unbound_account(async_sessionmaker(engine))
            refusals[name] = None
        except UnboundAccount as refused:
            refusals[name] = str(refused)
        finally:
            await engine.dispose()

    assert refusals["api"] is None
    assert "'wiki_owner'" in refusals["owner"]
    assert "'postgres'" in refusals["superuser"]


@pytest.mark.parametrize(
    "part, setting",
    [
        (["-c", "import course_work.main"], "WIKI_DATA_KEYS_FILE"),
        (["-c", "import course_work.main"], "WIKI_DATABASE_URL_FILE"),
        (["-m", "course_work.worker"], "WIKI_WORKER_DATABASE_URL_FILE"),
        (["-m", "course_work.worker"], "WIKI_DATA_KEYS_FILE"),
    ],
    ids=["api-data-keys", "api-database", "worker-database", "worker-data-keys"],
)
def test_the_api_and_the_worker_stop_at_start_naming_a_missing_secret_file(tmp_path, part, setting):
    missing = tmp_path / "not-there"
    key = os.environ["WIKI_DATA_KEYS"].split()[1]

    started = subprocess.run(
        [sys.executable, *part],
        cwd=ROOT,
        env={**os.environ, setting: str(missing)},
        capture_output=True,
        text=True,
    )

    assert started.returncode != 0
    assert str(missing) in started.stderr
    assert setting in started.stderr
    assert key not in started.stdout + started.stderr


@pytest.mark.parametrize("part", [["-c", "import course_work.main"], ["-m", "course_work.worker"]], ids=["api", "worker"])
def test_the_api_and_the_worker_stop_at_start_without_the_data_keys(part):
    without = {name: value for name, value in os.environ.items() if not name.startswith("WIKI_DATA_KEYS")}

    started = subprocess.run([sys.executable, *part], cwd=ROOT, env=without, capture_output=True, text=True)

    assert started.returncode != 0
    assert "data keys" in started.stderr
    assert "WIKI_DATA_KEYS_FILE" in started.stderr
