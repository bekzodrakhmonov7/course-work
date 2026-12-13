"""Answer memory: the first question of a chat session that ended answered is remembered, and the same first question
asked again while nothing it was keyed on changed is answered by replaying it, without the answering or checking model.

The key is the question as a gap normalises it, the hub, the answering, reranking and checking models, the prompt
version, the passages given with their versions, the sentences given in the order of their quote numbers, and how many
neighbours to each side a chosen sentence is given with. Search and reranking run on every question, so a changed page
gives other passage versions, so another key, and a changed number of neighbours another too: nothing is ever cleared.
The sentences given are in the key because a replayed answer names them by quote number: whatever gives other sentences
of the same passages, or the same in another order, gives another key, be it the setting "sentences given", the
prompt's limit or, for the neighbours, the passage overlap. An entry is removed with the question record it was made
with (`question_records.remove_past_their_time`).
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
    given: Iterable[tuple[uuid.UUID, str]],
    neighbours_each_side: int,
) -> str:
    """The digest of the key of the first question `question` asked in the hub `hub_id`, answered by `models` (the
    answering model's provider and name, the reranking and the checking model's names) with the prompt of
    `prompt_version` from the passages `found`, as the question record keeps them, and the sentences `given`, each as
    its passage's id and its text, in the order of their quote numbers, each chosen sentence given with
    `neighbours_each_side` neighbours to each side."""
    passages = sorted(
        (p.get("passage_id"), p.get("page_version_id"), p.get("attachment_version_id")) for p in found
    )
    sentences = [(str(passage_id), text) for passage_id, text in given]
    key = [grouping_key(question), str(hub_id), list(models), prompt_version, passages, sentences, neighbours_each_side]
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
