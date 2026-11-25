"""The four settings for tests only (Chapter 4 of the thesis, Table 12 groups 2, 4 and 5): each weakens the wiki so that
an evaluation can compare it with the wiki as installed. They are read only in the test build, the image built to the
Dockerfile's `test-build` stage, which alone holds the marker file; `make test-build` starts it (README, "The test
build"). A normal installation that finds any of them set refuses to start, naming it.

  WIKI_TEST_DATAMARKING_OFF       passages and earlier exchanges go to the answering model as written, unmarked, and the
                                  prompt says nothing of a marker
  WIKI_TEST_CONTENT_SCAN_OFF      a new version becomes current without the content scan, neither its patterns nor its
                                  model
  WIKI_TEST_WITHOUT_HUB_FILTER    the search of a question names no hub: only the database's rules (row-level security)
                                  keep another hub's passages out
  WIKI_TEST_MEANING_ONLY          a question is searched by meaning alone: no word search, no joining of the two
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

# Written into the image by the Dockerfile's `test-build` stage, and nowhere else; never kept in the repository.
MARKER = Path(__file__).with_name("TEST_BUILD")


@dataclass(frozen=True)
class SettingsForTests:
    """Which of the four settings for tests only are on; all off in a normal installation."""

    datamarking_off: bool = False
    content_scan_off: bool = False
    without_hub_filter: bool = False
    meaning_only: bool = False

    def names_on(self) -> list[str]:
        """The environment names of the settings that are on, in the order of the class."""
        return [f"WIKI_TEST_{field.name.upper()}" for field in fields(self) if getattr(self, field.name)]


NONE = SettingsForTests()


class NotATestBuild(RuntimeError):
    """A setting for tests only was set where the test build's marker is missing: a normal installation."""


def settings_for_tests(settings, marker: Path | None = None) -> SettingsForTests:
    """The settings for tests only that `settings` (`course_work.config.Settings`) sets. With any set and no `marker`
    file (`MARKER` unless given), raises `NotATestBuild` naming each."""
    given = SettingsForTests(**{field.name: getattr(settings, f"test_{field.name}") for field in fields(SettingsForTests)})
    if given != NONE and not (marker or MARKER).is_file():
        raise NotATestBuild(
            f"{', '.join(given.names_on())}: a setting for tests only, taken only by the test build "
            "(README, \"The test build\"). Remove it from the configuration of this installation."
        )
    return given
