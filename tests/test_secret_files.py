"""A secret is read from its file when one is given, and from the environment otherwise (SR-10).

The secrets are the wiki's secret, each database account's address with its password and the mail server's password.
Each has a setting of its own name ending in `_FILE` that names the file. tests/conftest.py fixes the secrets in the
environment, as development's `.env` does.
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from course_work.config import SECRET_SETTINGS, SecretFileUnreadable, Settings
from course_work.database import ENGINE_OPTIONS, UnboundAccount, refuse_an_unbound_account
from tests.accounts import url_as

ROOT = Path(__file__).resolve().parent.parent


def _file(folder: Path, name: str, content: str) -> Path:
    path = folder / name
    path.write_text(content, encoding="utf-8")
    return path


def test_the_wikis_secret_is_read_from_its_file_without_the_whitespace_around_it(tmp_path):
    secret = secrets.token_urlsafe(48)

    settings = Settings(_env_file=None, jwt_secret_key_file=_file(tmp_path, "wiki_secret", f"  {secret}\r\n\n"))

    assert settings.jwt_secret_key == secret
    settings.validate_runtime_security()


def test_every_secret_can_be_given_as_a_file(tmp_path):
    assert set(SECRET_SETTINGS) == {
        "jwt_secret_key",
        "database_url",
        "worker_database_url",
        "expirer_database_url",
        "owner_database_url",
        "superuser_database_url",
        "smtp_password",
    }
    secret = secrets.token_urlsafe(48)
    files = {"jwt_secret_key_file": _file(tmp_path, "wiki_secret", secret + "\n")}
    for account in ("api", "worker", "expirer", "owner", "superuser"):
        name = "database_url_file" if account == "api" else f"{account}_database_url_file"
        files[name] = _file(tmp_path, account, f"postgresql://{account}:pw-of-{account}@database:5432/wiki\n")
    files["smtp_password_file"] = _file(tmp_path, "mail", "mail password\n")

    settings = Settings(_env_file=None, **files)

    assert settings.jwt_secret_key == secret
    assert settings.smtp_password == "mail password"
    # What the commands that make the accounts, migrate and create the first system administrator read.
    for account in ("api", "worker", "expirer", "owner", "superuser"):
        assert settings.url_of(account) == f"postgresql+asyncpg://{account}:pw-of-{account}@database:5432/wiki"


def test_a_secret_file_is_named_by_a_setting_ending_in_file(tmp_path, monkeypatch):
    secret = secrets.token_urlsafe(48)
    monkeypatch.setenv("WIKI_JWT_SECRET_KEY_FILE", str(_file(tmp_path, "wiki_secret", secret)))
    monkeypatch.setenv("WIKI_WORKER_DATABASE_URL_FILE", str(_file(tmp_path, "worker", "postgresql://w:pw@database/wiki")))
    # In the production project no secret is in a container's environment.
    monkeypatch.delenv("WIKI_JWT_SECRET_KEY")

    settings = Settings(_env_file=None)

    assert settings.jwt_secret_key == secret
    assert settings.url_of("worker") == "postgresql+asyncpg://w:pw@database/wiki"


def test_with_no_file_given_the_secrets_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("WIKI_SMTP_PASSWORD", "from the environment")

    settings = Settings(_env_file=None)

    assert settings.jwt_secret_key == os.environ["WIKI_JWT_SECRET_KEY"]
    assert settings.url_of("owner") == os.environ["WIKI_OWNER_DATABASE_URL"]
    assert settings.smtp_password == "from the environment"


def test_with_no_file_given_the_secrets_are_read_from_the_environment_file(tmp_path, monkeypatch):
    secret = secrets.token_urlsafe(48)
    monkeypatch.delenv("WIKI_JWT_SECRET_KEY")

    settings = Settings(_env_file=_file(tmp_path, ".env", f"WIKI_JWT_SECRET_KEY={secret}\n"))

    assert settings.jwt_secret_key == secret


@pytest.mark.parametrize("setting", sorted(["jwt_secret_key", "database_url", "owner_database_url", "smtp_password"]))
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
            Settings(_env_file=None, jwt_secret_key_file=unreadable)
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


def test_a_short_secret_read_from_a_file_is_refused_without_its_content(tmp_path):
    with pytest.raises(ValidationError) as refused:
        Settings(_env_file=None, jwt_secret_key_file=_file(tmp_path, "wiki_secret", "short-secret-in-a-file\n"))

    assert "at least 32 characters" in str(refused.value)
    assert "short-secret-in-a-file" not in str(refused.value)
    assert "short-secret-in-a-file" not in repr(refused.value)


def test_a_short_secret_from_the_environment_is_refused_without_its_content(monkeypatch):
    monkeypatch.setenv("WIKI_JWT_SECRET_KEY", "short-secret-in-the-environment")

    with pytest.raises(ValidationError) as refused:
        Settings(_env_file=None)

    assert "short-secret-in-the-environment" not in str(refused.value)


def test_a_placeholder_secret_read_from_a_file_is_refused(tmp_path):
    settings = Settings(_env_file=None, jwt_secret_key_file=_file(tmp_path, "wiki_secret", "replace-with-a-long-random-secret\n"))

    with pytest.raises(RuntimeError, match="known weak value") as refused:
        settings.validate_runtime_security()

    assert "replace-with-a-long-random-secret" not in str(refused.value)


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
        (["-c", "import course_work.main"], "WIKI_JWT_SECRET_KEY_FILE"),
        (["-c", "import course_work.main"], "WIKI_DATABASE_URL_FILE"),
        (["-m", "course_work.worker"], "WIKI_WORKER_DATABASE_URL_FILE"),
        (["-m", "course_work.worker"], "WIKI_JWT_SECRET_KEY_FILE"),
    ],
    ids=["api-secret", "api-database", "worker-database", "worker-secret"],
)
def test_the_api_and_the_worker_stop_at_start_naming_a_missing_secret_file(tmp_path, part, setting):
    missing = tmp_path / "not-there"
    secret = os.environ["WIKI_JWT_SECRET_KEY"]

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
    assert secret not in started.stdout + started.stderr
