from pathlib import Path

from course_work.config import Settings

ENV_EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"


def test_the_public_address_is_kept_without_a_trailing_slash() -> None:
    settings = Settings(_env_file=None, public_url="https://wiki.example.org/")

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


def test_the_example_file_names_the_data_keys_and_not_the_wikis_old_secret():
    example = ENV_EXAMPLE.read_text(encoding="utf-8")

    assert "JWT" not in example.upper()
    assert "WIKI_DATA_KEYS" in example
