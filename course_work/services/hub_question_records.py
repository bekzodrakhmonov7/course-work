"""A hub's question records as its hub administrators read them (FR-21, GLOSSARY "Question record").

Each record is served with the day it was asked but no time of day, and never who asked nor its chat session. The
query asks for the hub's records alone and is joined to no user and no chat session; the passages found are named by
their page or attachment as it is now.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from math import ceil
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import (
    Attachment,
    AttachmentVersion,
    NotFoundReason,
    Page,
    PageVersion,
    QuestionEnd,
    QuestionRecord,
)

PER_PAGE = 50


@dataclass(frozen=True)
class FoundPassage:
    """A passage given to the answering model: its page or attachment, its title now, its version and its scores.
    The page or attachment, title and number are None once the version no longer exists."""

    page_id: UUID | None
    attachment_id: UUID | None
    title: str | None
    version_id: UUID
    version_number: int | None
    distance: float | None
    meaning_place: int | None
    word_place: int | None


@dataclass(frozen=True)
class ServedRecord:
    id: UUID
    # The UTC day it was asked.
    asked_on: date
    question: str
    answer: str
    end: QuestionEnd
    reason: NotFoundReason | None
    prompt_version: int | None
    provider: str | None
    location: str | None
    model: str | None
    search_ms: int | None
    first_words_ms: int | None
    total_ms: int
    tokens_in: int | None
    tokens_out: int | None
    found: list[FoundPassage]
    named: list[int]
    invented: list[int]


@dataclass(frozen=True)
class RecordsPage:
    """A page of a hub's records, newest first; `pages` is 0 when there are none."""

    records: list[ServedRecord]
    page: int
    pages: int
    total: int


async def records_page(
    session: AsyncSession,
    hub_id: UUID,
    *,
    end: QuestionEnd | None = None,
    from_: date | None = None,
    to: date | None = None,
    page: int = 1,
) -> RecordsPage:
    """The hub's records, newest first, `PER_PAGE` a page: those that ended `end`, asked from the UTC day `from_` to
    the UTC day `to`, both included."""
    conditions = [QuestionRecord.hub_id == hub_id]
    if end is not None:
        conditions.append(QuestionRecord.end == end)
    if from_ is not None:
        conditions.append(QuestionRecord.asked_at >= _start_of(from_))
    if to is not None:
        conditions.append(QuestionRecord.asked_at < _start_of(to + timedelta(days=1)))
    total = await session.scalar(select(func.count()).select_from(QuestionRecord).where(*conditions))
    records = list(
        await session.scalars(
            select(QuestionRecord)
            .where(*conditions)
            .order_by(QuestionRecord.asked_at.desc(), QuestionRecord.id.desc())
            .offset((page - 1) * PER_PAGE)
            .limit(PER_PAGE)
        )
    )
    return RecordsPage(records=await served(session, records), page=page, pages=ceil(total / PER_PAGE), total=total)


async def served(session: AsyncSession, records: list[QuestionRecord]) -> list[ServedRecord]:
    """The records as a hub administrator is served them, their passages named as they are now."""
    found = [passage for record in records for passage in record.found]
    pages = await _pages(session, {UUID(p["page_version_id"]) for p in found if p.get("page_version_id")})
    attachments = await _attachments(
        session, {UUID(p["attachment_version_id"]) for p in found if p.get("attachment_version_id")}
    )
    return [_served(record, pages, attachments) for record in records]


def _served(record: QuestionRecord, pages: dict, attachments: dict) -> ServedRecord:
    return ServedRecord(
        id=record.id,
        asked_on=record.asked_at.astimezone(UTC).date(),
        question=record.question,
        answer=record.answer,
        end=record.end,
        reason=record.reason,
        prompt_version=record.prompt_version,
        provider=record.provider,
        location=record.location,
        model=record.model,
        search_ms=record.search_ms,
        first_words_ms=record.first_words_ms,
        total_ms=record.total_ms,
        tokens_in=record.tokens_in,
        tokens_out=record.tokens_out,
        found=[_passage(p, pages, attachments) for p in record.found],
        named=list(record.named),
        invented=list(record.invented),
    )


def _passage(given: dict, pages: dict, attachments: dict) -> FoundPassage:
    if given.get("page_version_id"):
        version_id = UUID(given["page_version_id"])
        page_id, title, number = pages.get(version_id, (None, None, None))
        attachment_id = None
    else:
        version_id = UUID(given["attachment_version_id"])
        attachment_id, title, number = attachments.get(version_id, (None, None, None))
        page_id = None
    return FoundPassage(
        page_id=page_id,
        attachment_id=attachment_id,
        title=title,
        version_id=version_id,
        version_number=number,
        distance=given.get("distance"),
        meaning_place=given.get("meaning_place"),
        word_place=given.get("word_place"),
    )


async def _pages(session: AsyncSession, version_ids: set[UUID]) -> dict[UUID, tuple[UUID, str, int]]:
    if not version_ids:
        return {}
    rows = await session.execute(
        select(PageVersion.id, Page.id, Page.title, PageVersion.version_number)
        .join(Page, Page.id == PageVersion.page_id)
        .where(PageVersion.id.in_(version_ids))
    )
    return {version_id: (page_id, title, number) for version_id, page_id, title, number in rows}


async def _attachments(session: AsyncSession, version_ids: set[UUID]) -> dict[UUID, tuple[UUID, str, int]]:
    if not version_ids:
        return {}
    rows = await session.execute(
        select(AttachmentVersion.id, Attachment.id, Attachment.filename, AttachmentVersion.version_number)
        .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
        .where(AttachmentVersion.id.in_(version_ids))
    )
    return {version_id: (attachment_id, title, number) for version_id, attachment_id, title, number in rows}


def _start_of(day: date) -> datetime:
    return datetime.combine(day, time(), tzinfo=UTC)
