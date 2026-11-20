"""A hub's gap report: its questions that ended "not found", grouped into gaps (GLOSSARY "Gap report", "Gap").

Made each time from the question records as they are; nothing of its own is stored.
"""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.folding import folded
from course_work.models import NotFoundReason, QuestionEnd, QuestionRecord


@dataclass(frozen=True)
class Gap:
    """One question that ended "not found", however many times asked: never who asked nor the time of day."""

    # As written in the latest asking.
    question: str
    times_asked: int
    # The UTC day of the latest asking.
    last_asked_on: date
    # That of the latest asking.
    reason: NotFoundReason


def grouping_key(question: str) -> str:
    """What two questions must share to be one gap: the text with case and Latin marks folded, runs of whitespace one
    space, and punctuation and whitespace at either end taken off; punctuation inside is kept."""
    words = " ".join(folded(question).split())
    start, end = 0, len(words)
    while start < end and _set_aside_at_an_end(words[start]):
        start += 1
    while end > start and _set_aside_at_an_end(words[end - 1]):
        end -= 1
    return words[start:end]


def _set_aside_at_an_end(char: str) -> bool:
    return char.isspace() or unicodedata.category(char).startswith("P")


def gaps(records: Iterable[QuestionRecord]) -> list[Gap]:
    """The gaps the "not found" records make: one per grouping key, its text, day and reason those of its latest
    asking (the record id breaking an exact tie); the most asked first, then the most recently asked, then by text."""
    groups: dict[str, list[QuestionRecord]] = {}
    for record in records:
        groups.setdefault(grouping_key(record.question), []).append(record)
    gathered = [
        _Gathered(latest=max(group, key=lambda r: (r.asked_at, r.id)), times_asked=len(group))
        for group in groups.values()
    ]
    gathered.sort(key=lambda g: (-g.times_asked, _latest_first(g.latest.asked_at), g.latest.question))
    return [
        Gap(
            question=g.latest.question,
            times_asked=g.times_asked,
            last_asked_on=g.latest.asked_at.astimezone(UTC).date(),
            reason=g.latest.reason,
        )
        for g in gathered
    ]


@dataclass(frozen=True)
class _Gathered:
    """The records of one gap, as far as the report needs them: the latest asking and how many there are."""

    latest: QuestionRecord
    times_asked: int


def _latest_first(at: datetime) -> int:
    """A sort key putting the later time first, to the microsecond."""
    return (_EPOCH - at) // timedelta(microseconds=1)


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


async def gap_report(session: AsyncSession, hub_id: UUID) -> list[Gap]:
    """The hub's gaps, from its records that ended "not found"; the worker has already removed those past their
    period."""
    return gaps(
        await session.scalars(
            select(QuestionRecord).where(QuestionRecord.hub_id == hub_id, QuestionRecord.end == QuestionEnd.not_found)
        )
    )
