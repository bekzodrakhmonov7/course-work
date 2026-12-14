"""A hub's question records as its hub administrators read them (FR-21, GLOSSARY "Question record").

Each record is served with the day it was asked but no time of day, and never who asked nor its chat session. The
query asks for the hub's records alone and is joined to no user and no chat session; the passages found are named by
their page or attachment as it is now.
"""

import csv
import enum
import io
import json
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import Select, select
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
from course_work.paging import PER_PAGE, in_period, page_of

class ExportFormat(str, enum.Enum):
    csv = "csv"
    json = "json"


@dataclass(frozen=True)
class FoundPassage:
    """A passage given to the answering model: its page or attachment, its title now, its version and its scores.
    The page or attachment, title and number are None once the version no longer exists; the passage's id and its
    0-based position within its page text or attachment are None for a record made before they were kept."""

    passage_id: UUID | None
    position: int | None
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
    # What an answer built from quotes was built from, as the record keeps it (`QuestionRecord`): the quotes shown, the
    # sentences removed with why and the checking model's probability, the reranking model's scores of the sentences
    # given, the reranking and checking models, and whether the answer was given again from memory.
    quotes: list[dict] | None
    removed: list[dict] | None
    reranking_scores: list[float] | None
    reranking_model: str | None
    checking_model: str | None
    from_memory: bool
    # Whether the answer was cut at the most tokens its answering model is asked for.
    answer_cut: bool


@dataclass(frozen=True)
class RecordsPage:
    """A page of a hub's records, newest first; `pages` is 0 when there are none."""

    records: list[ServedRecord]
    page: int
    pages: int
    total: int


def _kept(hub_id: UUID, now: datetime) -> Select:
    """The hub's records still kept at `now`, newest first: one whose period has passed is no longer served, though
    the worker may not have removed it yet."""
    return (
        select(QuestionRecord)
        .where(QuestionRecord.hub_id == hub_id, QuestionRecord.kept_until > now)
        .order_by(QuestionRecord.asked_at.desc(), QuestionRecord.id.desc())
    )


async def records_page(
    session: AsyncSession,
    hub_id: UUID,
    *,
    now: datetime,
    end: QuestionEnd | None = None,
    from_: date | None = None,
    to: date | None = None,
    page: int = 1,
) -> RecordsPage:
    """The hub's records still kept, newest first, `PER_PAGE` a page: those that ended `end`, asked from the UTC day
    `from_` to the UTC day `to`, both included."""
    statement = _kept(hub_id, now).where(
        *in_period(
            QuestionRecord.asked_at,
            from_ and _start_of(from_),
            to and _start_of(to + timedelta(days=1)),
        )
    )
    if end is not None:
        statement = statement.where(QuestionRecord.end == end)
    rows, pages, total = await page_of(session, statement, page)
    return RecordsPage(records=await served(session, [record for record, in rows]), page=page, pages=pages, total=total)


async def every_record(session: AsyncSession, hub_id: UUID, *, now: datetime) -> list[ServedRecord]:
    """Every record of the hub still kept, newest first, as an export holds them."""
    return await served(session, list(await session.scalars(_kept(hub_id, now))))


def as_csv(rows: list[dict]) -> bytes:
    """The records as CSV, one row per record, its lists written as JSON text, in UTF-8 with a BOM so that a
    spreadsheet reads Lithuanian letters. `rows` are the records as JSON objects, all with the same keys. A text
    that a spreadsheet would run as a formula is written after an apostrophe (OWASP "CSV injection")."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_FIELDS)
    for row in rows:
        writer.writerow(
            json.dumps(row[field], ensure_ascii=False) if isinstance(row[field], list) else _not_a_formula(row[field])
            for field in CSV_FIELDS
        )
    return out.getvalue().encode("utf-8-sig")


CSV_FIELDS = [field.name for field in fields(ServedRecord)]
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _not_a_formula(value):
    """`value`, after an apostrophe if it is a text a spreadsheet would read as a formula."""
    return "'" + value if isinstance(value, str) and value.startswith(_FORMULA_STARTS) else value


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
        quotes=record.quotes,
        removed=record.removed,
        reranking_scores=record.reranking_scores,
        reranking_model=record.reranking_model,
        checking_model=record.checking_model,
        from_memory=record.from_memory,
        answer_cut=record.answer_cut,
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
        passage_id=UUID(given["passage_id"]) if given.get("passage_id") else None,
        position=given.get("position"),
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
