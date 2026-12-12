"""A value the operator set in the environment that is now a wiki-wide setting, set on the administration page, is
ignored: the wiki starts, warning in its log of each such name, and the page is the one source of the value (GLOSSARY
"Wiki-wide setting", "Setting of the installation").

One name stands for `MOVED_TO_THE_PAGE` in the first two tests; the last checks that it names every environment
setting that moved.
"""

import logging

from course_work import config
from course_work.main import create_app

MOVED = "WIKI_A_MOVED_SETTING"


def test_the_api_starts_warning_of_a_moved_setting_set_in_the_environment_naming_it(monkeypatch, caplog):
    monkeypatch.setattr(config, "MOVED_TO_THE_PAGE", (MOVED,))
    monkeypatch.setenv(MOVED, "42")

    with caplog.at_level(logging.WARNING):
        create_app()

    [warning] = [record.getMessage() for record in caplog.records if MOVED in record.getMessage()]
    assert "administration page" in warning
    assert "42" not in warning


def test_a_moved_setting_not_set_is_not_warned_of(monkeypatch, caplog):
    monkeypatch.setattr(config, "MOVED_TO_THE_PAGE", (MOVED,))
    monkeypatch.delenv(MOVED, raising=False)

    with caplog.at_level(logging.WARNING):
        create_app()

    assert not [record for record in caplog.records if MOVED in record.getMessage()]


# The settings of the installation that moved to the administration page, as the evaluation's
# `course_work.config.Settings` read them (`git show evaluation:course_work/config.py`).
FORMER_ENVIRONMENT_SETTINGS = (
    "WIKI_SESSION_IDLE_MINUTES",
    "WIKI_SESSION_LIFETIME_HOURS",
    "WIKI_SMTP_HOST",
    "WIKI_SMTP_PORT",
    "WIKI_SMTP_USERNAME",
    "WIKI_SMTP_PASSWORD",
    "WIKI_SMTP_PASSWORD_FILE",
    "WIKI_SMTP_TLS",
    "WIKI_SMTP_TIMEOUT_SECONDS",
    "WIKI_MAIL_FROM",
    "WIKI_LARGEST_ATTACHMENT_MB",
    "WIKI_LARGEST_UNPACKED_ATTACHMENT_MB",
    "WIKI_INDEXING_DELAY_NOTICE_MINUTES",
    "WIKI_CHAT_EXCHANGES_SENT",
    "WIKI_SENTENCES_GIVEN",
    "WIKI_PROMPT_MAX_TOKENS",
    "WIKI_QUESTION_MAX_CHARS",
    "WIKI_QUESTIONS_PER_MINUTE",
    "WIKI_USER_DAILY_TOKENS",
    "WIKI_HUB_DAILY_TOKENS",
    "WIKI_MAX_WAITING_INDEXING_JOBS",
    "WIKI_ANSWER_FIRST_TOKEN_WAIT_SECONDS",
    "WIKI_ANSWER_BETWEEN_TOKENS_WAIT_SECONDS",
    "WIKI_AI_CHUNK_SIZE",
    "WIKI_AI_CHUNK_OVERLAP",
)


def test_every_environment_setting_moved_to_the_page_is_warned_of_and_no_longer_read(monkeypatch, caplog):
    for name in FORMER_ENVIRONMENT_SETTINGS:
        monkeypatch.setenv(name, "7")

    with caplog.at_level(logging.WARNING):
        create_app()

    warned = " ".join(record.getMessage() for record in caplog.records)
    assert [name for name in FORMER_ENVIRONMENT_SETTINGS if name not in warned] == []
    read = {f"WIKI_{field.upper()}" for field in config.Settings.model_fields}
    assert read & set(FORMER_ENVIRONMENT_SETTINGS) == set()
