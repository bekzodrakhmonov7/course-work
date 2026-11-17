"""The one rule that decides whether a password may be set.

A password is 12 to 128 characters long, is not on the list of unsafe
passwords, and does not contain the person's email address, the part of it
before the "@", or their name. Letter case is ignored in the comparisons. No
character classes are required (NIST SP 800-63B).

The rule is applied when a password is set, never at sign-in, so a password
stored before the rule existed keeps working.

The list of unsafe passwords is `unsafe_passwords.txt` beside this module: one
password per line, lowercased. It is the entries of 12 to 128 printable
characters from the NCSC list of the 100,000 most used passwords, plus a few
added by hand. Shorter ones are left out because the length requirement
already refuses them. Nothing outside the repository is asked.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

MIN_LENGTH = 12
MAX_LENGTH = 128

Requirement = Literal["too_short", "too_long", "unsafe", "contains_email", "contains_name"]

_MESSAGES: dict[str, str] = {
    "too_short": f"The password must be at least {MIN_LENGTH} characters long",
    "too_long": f"The password must be at most {MAX_LENGTH} characters long",
    "unsafe": "The password is on the list of unsafe passwords",
    "contains_email": "The password must not contain your email address",
    "contains_name": "The password must not contain your name",
}

_UNSAFE_PASSWORDS_FILE = Path(__file__).with_name("unsafe_passwords.txt")


class PasswordRefused(Exception):
    """A password that may not be set. `requirement` names the requirement that failed."""

    def __init__(self, requirement: Requirement) -> None:
        super().__init__(_MESSAGES[requirement])
        self.requirement: Requirement = requirement


@lru_cache
def _unsafe_passwords() -> frozenset[str]:
    lines = _UNSAFE_PASSWORDS_FILE.read_text(encoding="utf-8").splitlines()
    return frozenset(line.casefold() for line in lines if line)


def check_password(password: str, *, email: str, name: str | None) -> None:
    """Raise `PasswordRefused` unless `password` may be set by the person with this email address and name.

    The first requirement that fails is the one reported, in the order length,
    list of unsafe passwords, email address, name.
    """
    if len(password) < MIN_LENGTH:
        raise PasswordRefused("too_short")
    if len(password) > MAX_LENGTH:
        raise PasswordRefused("too_long")

    folded = password.casefold()
    if folded in _unsafe_passwords():
        raise PasswordRefused("unsafe")

    # An empty string is contained in every password, so an empty part is skipped.
    address = email.strip().casefold()
    local_part = address.rpartition("@")[0] or address
    if local_part and local_part in folded:
        raise PasswordRefused("contains_email")

    person_name = (name or "").strip().casefold()
    if person_name and person_name in folded:
        raise PasswordRefused("contains_name")
