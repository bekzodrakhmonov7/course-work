"""The AI notice: what every user is told before their first question, and their acknowledgments of it (GLOSSARY
"AI notice").

The text is fixed here, the same for everyone; the period of question records in it is the one in force.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import AiNoticeAcknowledgment
from course_work.services.question_records import kept_days

# Raised whenever the wording changes in meaning.
VERSION = 1
TITLE = "Before you ask"
_POINTS = (
    "Answers are written by an AI from this hub's pages. They can be wrong or miss something. Before you act on "
    "anything important, open the source under the answer or ask a person.",
    "Every question and its answer are kept as a record for {days} days, even if you delete the chat.",
    "The hub's editors and hub administrators may read questions to improve the documentation; your name is never "
    "shown beside a question. System administrators see only how many questions you asked.",
    "Records are used to improve the documentation and the assistant, never to judge you.",
    "Do not put anything personal in a question.",
)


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


async def current_notice(session: AsyncSession) -> Notice:
    """The notice as it is shown now, with the period in force."""
    days = await kept_days(session)
    return Notice(VERSION, days, TITLE, [point.format(days=days) for point in _POINTS])


async def has_acknowledged(session: AsyncSession, user_id: uuid.UUID) -> bool:
    return bool(await session.scalar(select(exists().where(AiNoticeAcknowledgment.user_id == user_id))))


async def ensure_acknowledged(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Raise `NotAcknowledged` unless the user has acknowledged the notice."""
    if not await has_acknowledged(session, user_id):
        raise NotAcknowledged()


async def acknowledge(session: AsyncSession, user_id: uuid.UUID, now: datetime) -> AiNoticeAcknowledgment:
    """Record that the user acknowledged the notice as it is now. Commits; adds a record, never changes one."""
    notice = await current_notice(session)
    acknowledgment = AiNoticeAcknowledgment(
        user_id=user_id, acknowledged_at=now, version=notice.version, kept_days=notice.kept_days
    )
    session.add(acknowledgment)
    await session.commit()
    return acknowledgment
