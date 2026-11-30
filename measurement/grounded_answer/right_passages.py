"""Part one of the grounded answer measurement: do the answers name the right passages.

Run by hand, with the embedding and answering models of the "not found" measurement, BGE-M3 and qwen3:4b-instruct
on the development setup's Ollama (`measurement.not_found.whole_way`), and the relevance limit of the reranking
model's entry in providers.toml (leave it out to have the answering model answer every question):

    uv run python -m measurement.grounded_answer.right_passages 0.25

It calls the answering model once for each of the 30 questions with an answer of the word search measurement. It
loads that measurement's corpus into the scratch database `grounded_answer_measurement` on the Postgres of
WIKI_DATABASE_URL and asks every question as the first question of a chat session of its own, through the server's
own steps (`stream_chat_response`). The answer and the passages it named are read from the question record. It
prints the share of answers naming at least one passage, the share naming the passage that holds the question's
expected `text`, and the share that ended "not found"; then every answer, sentence by sentence, beside the text of the
passages each sentence names, for reading by hand. The scratch database is dropped at the end; the working database
is never touched.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from dataclasses import dataclass
from uuid import UUID

from course_work.models import Hub, QuestionEnd, QuestionRecord, User
from course_work.services.ai.factory import Use, build_client
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.rag.ai_retrieval import quote_numbers
from measurement.not_found import whole_way
from measurement.word_search import (
    PROVIDER,
    Question,
    Unusable,
    embedding_model,
    expected_passages,
    indexed_corpus,
    load_questions,
)

SCRATCH_DATABASE = "grounded_answer_measurement"


@dataclass(frozen=True)
class Asked:
    question: Question
    record: QuestionRecord
    given: list[str]  # the text of each passage given to the answering model, in the order of its number
    holding: int | None  # the number of the passage given that holds the expected text; None when it was not given


class _Remembering:
    """The search index, remembering what it found last."""

    def __init__(self, index):
        self._index = index
        self.found = []

    async def search(self, query, hub_ids, *, asker=None, chat_session=None):
        self.found = await self._index.search(query, hub_ids, asker=asker, chat_session=chat_session)
        return self.found


async def ask(index, model_giver: ModelGiver, sessions, hub: Hub, asker: User, question: Question, expected: UUID):
    """Ask `question` as the first question of a new chat session, as the server does; `expected` is the id of the
    passage holding its answer."""
    remembering = _Remembering(index)
    record = await whole_way.ask(remembering, model_giver, sessions, hub, asker, question.question)
    ids = [passage.id for passage in remembering.found]
    holding = ids.index(expected) + 1 if expected in ids else None
    return Asked(question, record, [passage.text for passage in remembering.found], holding)


# A sentence ends at a line break, or at a full stop, "!" or "?" before a space or the end, the numbers after it
# included: the model writes "[1]" before the full stop as often as after it.
_SENTENCE_END = re.compile(r"[.!?](?:[ \t]*\[\d+\])*(?=\s|$)|\n")


def _sentences(answer: str) -> list[str]:
    ends = [m.end() for m in _SENTENCE_END.finditer(answer)]
    sentences = [answer[start:end].strip() for start, end in zip([0, *ends], [*ends, len(answer)])]
    return [sentence for sentence in sentences if sentence]


def _end(record: QuestionRecord) -> str:
    if record.end == QuestionEnd.not_found:
        return f"not found, {record.reason.value}"
    return record.end.value


def report(results: list[Asked], limit: float | None) -> str:
    """The three shares, then every answer sentence by sentence, each beside the passages it names."""

    def share(label: str, count: int) -> str:
        return f"{label:<24}{count:>3}/{len(results)} {round(100 * count / len(results)):3d}%"

    lines = [
        f"Relevance limit: {'none, the answering model answers every question' if limit is None else limit}",
        share("Name a passage", sum(bool(a.record.named) for a in results)),
        share("Name the right passage", sum(a.holding in a.record.named for a in results)),
        share('Ended "not found"', sum(a.record.end == QuestionEnd.not_found for a in results)),
    ]
    for a in results:
        where = f"[{a.holding}]" if a.holding else "no passage given"
        lines += ["", f"{a.question.question} (the answer is in {where})", f"  {_end(a.record)}"]
        for sentence in _sentences(a.record.answer):
            lines.append(f"  {sentence}")
            named = sorted(quote_numbers(sentence, len(a.given)).named)
            lines += [f"      [{n}] {' '.join(a.given[n - 1].split())}" for n in named]
    return "\n".join(lines)


async def _measure(model, answering, limit: float | None, questions: list[Question]) -> list[Asked]:
    """Ask `questions` over the corpus, each by the same member of its hub, in a scratch database dropped after, with
    the embedding model `model`, the reranking model of the relevance limit `limit` and the answering model
    `answering`."""
    corpus = indexed_corpus(
        model, SCRATCH_DATABASE, provider=whole_way.provider(), answering=answering, relevance_limit=limit
    )
    async with corpus as (index, model_giver, sessions, hub, pages):
        asker = await whole_way.a_member(sessions, hub)
        expected = await expected_passages(sessions, pages, questions)
        return [
            await ask(index, model_giver, sessions, hub, asker, question, passage)
            for question, passage in zip(questions, expected, strict=True)
        ]


def run(argv: list[str] | None, prog: str, measure, report) -> int:
    """Run a part of the measurement in this terminal: `measure(model, answering, limit)` asks its questions and
    `report(results, limit)` says what came out. Returns the process's exit status."""
    parser = argparse.ArgumentParser(prog=prog)
    parser.add_argument(
        "limit", nargs="?", type=float, help="the relevance limit of the reranking model; without it none applies"
    )
    limit = parser.parse_args(argv).limit
    model = embedding_model()
    print(f"Answering model: {whole_way.ANSWERING_MODEL.name} of {PROVIDER.name} at {PROVIDER.address}")
    answering = build_client(whole_way.provider(), whole_way.ANSWERING_MODEL.name, Use.answering)
    try:
        results = asyncio.run(measure(model, answering, limit))
    except Unusable as unusable:
        print(f"Nothing was measured: {unusable}.", file=sys.stderr)
        return 1
    # The Lithuanian text, also when the output goes to a file on Windows.
    sys.stdout.reconfigure(encoding="utf-8")
    print(report(results, limit))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    return run(
        argv,
        "python -m measurement.grounded_answer.right_passages",
        lambda model, answering, limit: _measure(model, answering, limit, load_questions()),
        report,
    )


if __name__ == "__main__":
    sys.exit(main())
