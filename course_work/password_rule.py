"""The one rule that decides whether a password may be set.

A password is as long as the wiki-wide setting allows, 12 to 128 characters
until a system administrator sets other lengths (never shorter than 8), is not on the list of unsafe
passwords, and does not contain a word of the person's name or of the part of
their email address before the "@". A word is a run of letters and digits at
least four characters long: "Nina Petrova" forbids "nina" and "petrova", so
"ninapetrova2026" is refused, and the address ed@example.com forbids nothing,
or every password with "ed" in it would be refused. Letter case is ignored in
the comparisons. No character classes are required (NIST SP 800-63B).

The rule is applied when a password is set, never at sign-in, so a password
stored before the rule existed keeps working.

The list of unsafe passwords is `unsafe_passwords.txt` beside this module: one
password per line, lowercased. It is the entries of 12 to 128 printable
characters from the NCSC list of the 100,000 most used passwords, plus a few
added by hand. Shorter ones are left out: they were refused by length when the list was made. A shortest length
set below 12 lets those through; the list does not cover them. Nothing outside the repository is asked.
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from course_work.models import PasswordRuleSettings
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import WikiWideSetting

# The lengths until a system administrator sets others.
MIN_LENGTH = 12
MAX_LENGTH = 128
# The bounds of what a system administrator sets: a password is never allowed shorter than 8 characters.
SHORTEST_AT_LEAST = 8
SHORTEST_AT_MOST = 64
LONGEST_AT_LEAST = 64
LONGEST_AT_MOST = 1024

# Read by whoever checks a password: `check_password(..., **await PASSWORD_RULE.get(session))`.
PASSWORD_RULE = WikiWideSetting(
    PasswordRuleSettings, {"shortest": MIN_LENGTH, "longest": MAX_LENGTH}, EventType.password_rule_set
)
# Shorter parts of a name or an address are not looked for in a password.
MIN_WORD_LENGTH = 4

Requirement = Literal["too_short", "too_long", "unsafe", "contains_email", "contains_name"]

_MESSAGES: dict[str, str] = {
    "too_short": "The password must be at least {length} characters long",
    "too_long": "The password must be at most {length} characters long",
    "unsafe": "The password is on the list of unsafe passwords",
    "contains_email": "The password must not contain your email address",
    "contains_name": "The password must not contain your name",
}

_UNSAFE_PASSWORDS_FILE = Path(__file__).with_name("unsafe_passwords.txt")


class PasswordRefused(Exception):
    """A password that may not be set. `requirement` names the requirement that failed."""

    def __init__(self, requirement: Requirement, length: int | None = None) -> None:
        super().__init__(_MESSAGES[requirement].format(length=length))
        self.requirement: Requirement = requirement


@lru_cache
def _unsafe_passwords() -> frozenset[str]:
    lines = _UNSAFE_PASSWORDS_FILE.read_text(encoding="utf-8").splitlines()
    return frozenset(line.casefold() for line in lines if line)


def check_password(
    password: str, *, email: str, name: str | None, shortest: int = MIN_LENGTH, longest: int = MAX_LENGTH
) -> None:
    """Raise `PasswordRefused` unless `password` may be set by the person with this email address and name, and is
    `shortest` to `longest` characters long: the lengths in force, given by the caller.

    The first requirement that fails is the one reported, in the order length,
    list of unsafe passwords, email address, name.
    """
    if len(password) < shortest:
        raise PasswordRefused("too_short", shortest)
    if len(password) > longest:
        raise PasswordRefused("too_long", longest)

    folded = password.casefold()
    if folded in _unsafe_passwords():
        raise PasswordRefused("unsafe")

    local_part = email.strip().rpartition("@")[0] or email
    if _contains_a_word_of(local_part, folded):
        raise PasswordRefused("contains_email")
    if _contains_a_word_of(name or "", folded):
        raise PasswordRefused("contains_name")


def _contains_a_word_of(text: str, folded_password: str) -> bool:
    words = re.split(r"[\W_]+", text.casefold())
    return any(len(word) >= MIN_WORD_LENGTH and word in folded_password for word in words)
