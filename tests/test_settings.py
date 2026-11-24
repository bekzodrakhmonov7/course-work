import secrets
from pathlib import Path

import pytest

from course_work.config import Settings

ENV_EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"


def example_secret() -> str:
    """The value `.env.example` gives WIKI_JWT_SECRET_KEY, read from the file itself."""
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "WIKI_JWT_SECRET_KEY":
            return value.strip()
    raise AssertionError(".env.example does not set WIKI_JWT_SECRET_KEY")


def settings_with_secret(secret: str) -> Settings:
    return Settings(_env_file=None, jwt_secret_key=secret)


def test_the_placeholder_secret_from_the_example_file_is_refused() -> None:
    settings = settings_with_secret(example_secret())

    with pytest.raises(RuntimeError, match="known weak value"):
        settings.validate_runtime_security()


def test_a_generated_secret_is_accepted() -> None:
    settings = settings_with_secret(secrets.token_urlsafe(48))

    settings.validate_runtime_security()


def test_the_public_address_is_kept_without_a_trailing_slash() -> None:
    settings = Settings(_env_file=None, jwt_secret_key=secrets.token_urlsafe(48), public_url="https://wiki.example.org/")

    assert settings.public_url == "https://wiki.example.org"


def test_the_example_file_points_email_at_the_mail_catcher_from_compose() -> None:
    example = dict(
        line.split("=", 1)
        for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.startswith("#")
    )
    compose = (ENV_EXAMPLE.parent / "compose.development.yaml").read_text(encoding="utf-8")

    assert (example["WIKI_SMTP_HOST"], example["WIKI_SMTP_PORT"], example["WIKI_SMTP_TLS"]) == ("127.0.0.1", "1025", "none")
    assert '"127.0.0.1:${WIKI_SMTP_PORT:-1025}:1025"' in compose


def test_no_setting_opens_registration_to_everyone():
    example = ENV_EXAMPLE.read_text(encoding="utf-8")

    assert "REGISTRATION" not in example.upper()
    assert not [name for name in Settings.model_fields if "registration" in name]
