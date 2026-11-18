"""The names of attachments: when two are the same, and the names derived from one."""

from __future__ import annotations

LONGEST_NAME = 255


def folded(name: str) -> str:
    """The name as it is compared: trimmed, and folded to one letter case (full Unicode case folding).

    Two attachments of one page never have the same folded name.
    """
    return name.strip().casefold()


def numbered(name: str, number: int) -> str:
    """The name with `number` before its extension: "report (2).pdf"."""
    return _with_suffix(name, f" ({number})")


def with_version(name: str, number: int) -> str:
    """The name a version is downloaded under: "report (version 2).pdf"."""
    return _with_suffix(name, f" (version {number})")


def _with_suffix(name: str, suffix: str) -> str:
    stem, dot, extension = name.rpartition(".")
    if not stem:
        stem, dot, extension = name, "", ""
    # Shortened, if need be, to stay within the longest name.
    stem = stem[: max(0, LONGEST_NAME - len(suffix) - len(dot) - len(extension))]
    return f"{stem}{suffix}{dot}{extension}"
