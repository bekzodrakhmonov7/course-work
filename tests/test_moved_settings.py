"""A value the operator set in the environment that is now a wiki-wide setting, set on the administration page, is
ignored: the wiki starts, warning in its log of each such name, and the page is the one source of the value (GLOSSARY
"Wiki-wide setting", "Setting of the installation").

Each group of settings that moves to the page adds its names to `MOVED_TO_THE_PAGE`; here one name stands for them.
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
