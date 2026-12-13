"""Answer memory: the first question of a chat session that ended answered is remembered, and the same first question
asked again while nothing it was keyed on changed is answered by replaying it, without the answering or checking model.

The key is the question as a gap normalises it, the hub, the answering, reranking and checking models, the prompt
version and the passages given with their versions. Search and reranking run on every question, so a changed page
gives other passage versions, so another key: nothing is ever cleared. An entry is removed with the question record it
was made with (`question_records.remove_past_their_time`).
"""

import hashlib
import json
import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import AnswerMemoryEntry, QuestionRecord
from course_work.schemas import ChatSource
from course_work.services.gap_report import grouping_key

from .quotes import Part


def memory_key(
    question: str,
    hub_id: uuid.UUID,
    models: Iterable[str | None],
    prompt_version: int,
    found: Iterable[dict],
) -> str:
    """The digest of the key of the first question `question` asked in the hub `hub_id`, answered by `models` (the
    answering model's provider and name, the reranking and the checking model's names) with the prompt of
    `prompt_version` from the passages `found`, as the question record keeps them."""
    passages = sorted(
        (p.get("passage_id"), p.get("page_version_id"), p.get("attachment_version_id")) for p in found
    )
    key = [grouping_key(question), str(hub_id), list(models), prompt_version, passages]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


async def remembered(session: AsyncSession, key: str) -> AnswerMemoryEntry | None:
    return await session.scalar(select(AnswerMemoryEntry).where(AnswerMemoryEntry.key == key))


async def remember(
    session: AsyncSession, key: str, record: QuestionRecord, content: str, parts: list[dict]
) -> None:
    """Remember the answer of `record` under `key`, kept as long as `record`; one already remembered under it stays.
    Not committed."""
    await session.execute(
        insert(AnswerMemoryEntry)
        .values(
            key=key,
            hub_id=record.hub_id,
            content=content,
            parts=parts,
            answer=record.answer,
            named=record.named,
            invented=record.invented,
            quotes=record.quotes,
            removed=record.removed,
            kept_until=record.kept_until,
        )
        .on_conflict_do_nothing(index_elements=[AnswerMemoryEntry.key])
    )


def replayed_into(record: QuestionRecord, entry: AnswerMemoryEntry) -> None:
    """What the question record of an answer replayed keeps of it: as the record it was made with did."""
    record.answer, record.named, record.invented = entry.answer, entry.named, entry.invented
    record.quotes, record.removed = entry.quotes, entry.removed
    record.from_memory = True


def stored_parts(parts: list[dict]) -> list[Part]:
    """The parts of an answer as it was stored (`Part.stored`), to be sent again."""
    return [
        Part(
            p["kind"],
            p.get("text", ""),
            p.get("quote_numbers", []),
            [ChatSource.model_validate(q) for q in p["quotes"]],
        )
        for p in parts
    ]
