"""The AI notice: what every user is told before their first question, and their acknowledgments of it (GLOSSARY
"AI notice").

The text is fixed here, the same for everyone; the period of question records in it is the one in force.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import AiNoticeAcknowledgment
from course_work.services import question_records

# Raised whenever the wording changes in meaning.
VERSION = 3
TITLE = "Before you ask"
_POINTS = (
    "Answers are written by an AI from this hub's pages. They can be wrong or miss something. Before you act on "
    "anything important, open the source under the answer or ask a person.",
    "Every question and its answer are kept as a record for {days} days, even if you delete the chat.",
    "The hub's administrators may read questions and answers to improve the documentation, and its editors the "
    "questions that went unanswered; your name is never shown beside a question. System administrators see only how "
    "many questions you asked and how many tokens their answers used.",
    "Records are used to improve the documentation and the assistant, never to judge you.",
    "Do not put anything personal in a question.",
)


class NoticeChanged(Exception):
    """An acknowledgment of a version or period that is no longer the notice's."""

    def __init__(self) -> None:
        super().__init__("The AI notice has changed since it was shown. Read it again.")


class NotAcknowledged(Exception):
    """A question from a user who has not acknowledged the AI notice."""

    def __init__(self) -> None:
        super().__init__('Read the AI notice and press "I understand" before you ask.')


@dataclass(frozen=True)
class Notice:
    version: int
    kept_days: int
    title: str
    points: list[str]

    def is_shown_as(self, version: int, kept_days: int) -> bool:
        """Whether a notice shown with `version` and `kept_days` is this one."""
        return (version, kept_days) == (self.version, self.kept_days)


async def current_notice(session: AsyncSession) -> Notice:
    """The notice as it is shown now, with the period in force."""
    days = await question_records.kept_days(session)
    return Notice(VERSION, days, TITLE, [point.format(days=days) for point in _POINTS])


async def has_acknowledged(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """Whether the user's latest acknowledgment is of the notice as it is now: its version and the period in force."""
    notice = await current_notice(session)
    latest = (
        await session.execute(
            select(AiNoticeAcknowledgment.version, AiNoticeAcknowledgment.kept_days)
            .where(AiNoticeAcknowledgment.user_id == user_id)
            # The id settles two acknowledged at the same moment, as the worker's removal does.
            .order_by(AiNoticeAcknowledgment.acknowledged_at.desc(), AiNoticeAcknowledgment.id.desc())
            .limit(1)
        )
    ).first()
    return latest is not None and notice.is_shown_as(latest.version, latest.kept_days)


async def ensure_acknowledged(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Raise `NotAcknowledged` unless the user has acknowledged the notice as it is now."""
    if not await has_acknowledged(session, user_id):
        raise NotAcknowledged()


async def acknowledge(
    session: AsyncSession, user_id: uuid.UUID, now: datetime, *, version: int, kept_days: int
) -> AiNoticeAcknowledgment:
    """Record that the user acknowledged the notice of `version` and `kept_days` they were shown. Commits; adds a
    record, never changes one. Raises `NoticeChanged`, recording nothing, unless that is the notice as it is now."""
    notice = await current_notice(session)
    if not notice.is_shown_as(version, kept_days):
        raise NoticeChanged()
    acknowledgment = AiNoticeAcknowledgment(
        user_id=user_id, acknowledged_at=now, version=notice.version, kept_days=notice.kept_days
    )
    session.add(acknowledgment)
    await session.commit()
    return acknowledgment
