"""The tuning of the development set: passage size and the number of passages given (k).

Run by hand, once for each passage size, with the embedding model of the word search measurement:

    uv run python -m measurement.tuning 300 50

The development set is the corpus of the word search measurement (11 documents) and its 30 questions with an
answer, each naming the text of its expected passage.
It loads the corpus into the scratch database `tuning_measurement`, dropped at the end, cut into passages of
the size in tokens given first (500 when not given) with the overlap given second (50 when not given), and prints:

- the passages made: how many, and their mean length;
- for each k of KS, the share of questions with an answer whose expected passage is among the k passages the search
  gives (the server's search, by meaning and by words joined), overall and per kind, and the questions it missed.

The relevance limit is measured on its own (`measurement.not_found.relevance_limit`).

A passage is expected when it is a passage of the question's document holding every word of its text; with overlap
two may hold it. When no passage holds it, the passage size cut the text apart: the question is listed and counts as
missed. It calls no answering model, so the same corpus, passage size and embedding model give the same numbers.
"""

from __future__ import annotations

import asyncio
import sys
from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from course_work.models import PageChunk
from course_work.services.indexing_settings import PassageSize
from course_work.services.search_index import words
from measurement import word_search
from measurement.word_search import Unusable, embedding_model, indexed_corpus

SCRATCH_DATABASE = "tuning_measurement"
KS = (3, 5, 8, 10)


@dataclass(frozen=True)
class Passages:
    """The passages the corpus was cut into at one passage size."""

    size: int  # tokens, as set
    overlap: int  # tokens, as set
    count: int
    mean_chars: int


@dataclass(frozen=True)
class Asked:
    """One question with an answer: whether its expected passage was among the k given, for each k of KS."""

    question: word_search.Question
    cut_apart: bool  # no passage holds its text
    hit: dict[int, bool]


def expected_ids(text: str, passages: dict[UUID, str]) -> set[UUID]:
    """The passages (id -> text) of the expected document that hold every word of `text`."""
    wanted = set(words(text))
    return {passage_id for passage_id, passage in passages.items() if wanted <= set(words(passage))}


def report(passages: Passages, asked: list[Asked]) -> str:
    """The passages made, the hit rate of each k and the misses."""

    def share(hits: int, of: int) -> str:
        return f"{hits}/{of} {round(100 * hits / of):3d}%" if of else "-"

    lines = [
        f"Passage size: {passages.size} tokens, overlap {passages.overlap}",
        f"Passages made: {passages.count}, mean length {passages.mean_chars} characters",
        "",
        "Expected passage among the k given (questions with an answer):",
        (f"{'k':>4}  {'all':<12}" + "".join(f"{kind:<14}" for kind in word_search.KINDS)).rstrip(),
    ]
    for k in KS:
        cells = [share(sum(a.hit[k] for a in asked), len(asked))]
        for kind in word_search.KINDS:
            of_kind = [a for a in asked if a.question.kind == kind]
            cells.append(share(sum(a.hit[k] for a in of_kind), len(of_kind)))
        lines.append((f"{k:>4}  {cells[0]:<12}" + "".join(f"{cell:<14}" for cell in cells[1:])).rstrip())
    if cut := [a for a in asked if a.cut_apart]:
        lines += ["", "Text of the expected passage cut apart by this passage size (counted as missed):"]
        lines += [f"  [{a.question.kind}] {a.question.question}" for a in cut]
    for k in KS:
        if missed := [a for a in asked if not a.hit[k] and not a.cut_apart]:
            lines += ["", f"Missed with k = {k}:"]
            lines += [f"  [{a.question.kind}] {a.question.question}" for a in missed]
    return "\n".join(lines)


async def _measure(model, size: PassageSize) -> str:
    with_answer = word_search.load_questions()
    async with indexed_corpus(model, SCRATCH_DATABASE, passage_size=size) as (index, _, sessions, hub, pages):
        passages_of: dict[UUID, dict[UUID, str]] = defaultdict(dict)
        async with sessions() as session:
            for passage_id, page_id, content in await session.execute(
                select(PageChunk.id, PageChunk.page_id, PageChunk.content)
            ):
                passages_of[page_id][passage_id] = content
        every = [text for of_page in passages_of.values() for text in of_page.values()]
        passages = Passages(
            size.tokens, size.overlap, len(every), round(sum(map(len, every)) / len(every))
        )

        asked = []
        for question in with_answer:
            if question.document not in pages:
                raise Unusable(f"the corpus has no document {question.document}")
            expected = expected_ids(question.text, passages_of[pages[question.document].id])
            hit = {}
            for k in KS:
                given = await index.search(question.question, [hub.id], k)
                hit[k] = bool(expected & {passage.id for passage in given})
            asked.append(Asked(question, not expected, hit))
    return report(passages, asked)


def main() -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    # The Lithuanian questions, also when the output goes to a file on Windows, whose default encoding has no ą or š.
    sys.stdout.reconfigure(encoding="utf-8")
    size = PassageSize(*map(int, sys.argv[1:3]))
    model = embedding_model()
    try:
        print(asyncio.run(_measure(model, size)))
    except Unusable as unusable:
        print(f"Nothing was measured: {unusable}.", file=sys.stderr)
        return 1
    return 0
