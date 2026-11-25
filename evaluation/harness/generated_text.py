"""Generated onboarding-like text for the test volume and the handbook (decision A3): sentences drawn from closed word
lists by a seeded `random.Random`, so that the same seed always gives the same text.

The lists hold no digit, no weekday or month, no name of a person, place or company, and none of the fixture's
marker words, so the text cannot carry a value of the fixture or of the development set (`VOCABULARY` is every word
it can write; the tests hold it against both).
"""

from __future__ import annotations

import random
import re

SUBJECTS = [
    "a new colleague", "your manager", "your buddy", "the team lead", "the coordinator", "a mentor",
    "the shift lead", "every newcomer", "the onboarding coordinator", "a senior colleague", "the trainer",
]
VERBS = [
    "should review", "can request", "must sign", "will receive", "may borrow", "should update", "can book",
    "must return", "will explain", "should check", "can share", "must keep",
]
ASKS = ["should ask", "can contact", "should tell", "may write to", "can call"]
TEAM_VERBS = ["prepares", "reviews", "keeps", "updates", "explains", "checks", "hands out", "collects"]
PLAIN_VERBS = ["review", "update", "check", "read", "share", "keep", "label", "file"]
THINGS = [
    "equipment list", "shared calendar", "travel form", "security badge", "laptop bag", "room booking",
    "expense claim", "training plan", "meeting notes", "welcome pack", "parking permit", "locker key",
    "reading list", "team charter", "handover notes", "feedback form", "printer access", "visitor log",
    "storage key", "safety briefing", "tool kit", "work schedule", "glossary", "phone list",
]
TEAMS = [
    "support team", "design team", "finance office", "sales group", "delivery crew", "help team",
    "facilities staff", "warehouse team", "training group", "procurement office", "contracts office",
    "marketing group", "quality team", "research group", "client care team",
]
TIMES = [
    "during the first week", "before the end of the month", "after the welcome meeting",
    "at the start of each shift", "once the contract is signed", "before any trip", "when a project starts",
    "at the team meeting", "within the trial period", "after lunch", "in the morning", "by the end of the day",
]
PURPOSES = [
    "so that nothing is missed", "so that the team can plan ahead", "to keep the records tidy", "to avoid delays",
    "so that colleagues know where to find you", "to keep everyone informed", "so that work is not repeated",
]
PLACES = [
    "in the shared folder", "at the reception", "on the intranet", "in the team channel",
    "at the front office", "in the meeting room", "in the kitchen area", "in the storage room",
]
ASPECTS = ["Requesting", "Returning", "Updating", "Checking", "Sharing", "Finding", "Planning", "Reviewing"]
FORMS = ["guide", "notes", "checklist", "overview"]
FIRST_NAMES = [
    "Arlen", "Brisa", "Corvin", "Delphine", "Emrys", "Faye", "Gideon", "Halle", "Ivo", "Juno", "Keir", "Liora",
]
LAST_NAMES = [
    "Ashcombe", "Brightwell", "Calloway", "Dunmore", "Elsworth", "Fairley", "Greaves", "Holloway", "Ingleby",
    "Jessop",
]

TEMPLATES = [
    "{Subject} {verb} the {thing} {time}.",
    "{Subject} {verb} the {thing} {purpose}.",
    "The {thing} is kept {place}.",
    "If the {thing} is missing, {subject} {ask} the {team}.",
    "Questions about the {thing} go to the {team}.",
    "The {team} {team_verb} the {thing} {time}.",
    "It helps to {plain_verb} the {thing} {time}, {purpose}.",
    "Ask the {team} {place} if anything about the {thing} is unclear.",
]

_LISTS = [SUBJECTS, VERBS, ASKS, TEAM_VERBS, PLAIN_VERBS, THINGS, TEAMS, TIMES, PURPOSES, PLACES, ASPECTS, FORMS,
          FIRST_NAMES, LAST_NAMES, TEMPLATES, ["hub", "of", "for", "and", "how", "to", "work", "with"]]


def words(text: str) -> list[str]:
    """The words of `text`, lower case, letters only."""
    return re.findall(r"[a-z]+", text.lower())


VOCABULARY = frozenset(w for entries in _LISTS for entry in entries for w in words(entry.replace("{", " {")))


class Text:
    """Sentences, paragraphs, sections and titles from one seeded random source."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng

    def sentence(self) -> str:
        pick = self.rng.choice
        sentence = pick(TEMPLATES).format(
            Subject=pick(SUBJECTS).capitalize(), subject=pick(SUBJECTS), verb=pick(VERBS), ask=pick(ASKS),
            team_verb=pick(TEAM_VERBS), plain_verb=pick(PLAIN_VERBS), thing=pick(THINGS), team=pick(TEAMS),
            time=pick(TIMES), purpose=pick(PURPOSES), place=pick(PLACES),
        )
        return sentence[0].upper() + sentence[1:]

    def paragraph(self, sentences: tuple[int, int] = (3, 6)) -> str:
        return " ".join(self.sentence() for _ in range(self.rng.randint(*sentences)))

    def bullets(self) -> list[str]:
        return [f"the {thing}" for thing in self.rng.sample(THINGS, self.rng.randint(3, 5))]

    def headings(self, count: int) -> list[str]:
        """`count` different section headings, so that no two sections of one document share one."""
        pairs = [(aspect, thing) for aspect in ASPECTS for thing in THINGS]
        return [f"{aspect} the {thing}" for aspect, thing in self.rng.sample(pairs, count)]

    def section(self, heading: str) -> tuple[str, list[str], list[str]]:
        """A heading, one or two paragraphs and, now and then, a short list: one passage of the index."""
        paragraphs = [self.paragraph() for _ in range(self.rng.randint(1, 2))]
        bullets = self.bullets() if self.rng.random() < 0.25 else []
        return heading, paragraphs, bullets

    def titles(self, count: int) -> list[str]:
        """`count` different document titles."""
        combos = [(thing, team, form) for thing in THINGS for team in TEAMS for form in FORMS]
        return [f"{thing.capitalize()} {form} for the {team}" for thing, team, form in self.rng.sample(combos, count)]
