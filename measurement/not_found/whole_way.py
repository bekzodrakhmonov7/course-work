"""Part two of the "not found" measurement: every question the whole way, with a real answering model.

Run by hand, with the embedding and answering models from the usual settings
(`.env`), and the closeness limit part one printed (leave it out to measure the
answering model alone):

    uv run python -m measurement.not_found.whole_way 0.4237

It calls the paid answering model once for every question the limit does not
end. It loads the corpus of the word search measurement into the scratch
database `whole_way_measurement` on the Postgres of WIKI_DATABASE_URL and asks
every question as the first question of a chat session of its own, through the
server's own steps (`_stream_chat_response`): the closeness limit, then the
answering model and its mark. How each question ended is read from its question
record. The scratch database is dropped at the end; the working database is
never touched.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime

from sqlalchemy import select

from course_work.config import get_settings
from course_work.hub_access import HubAccess
from course_work.models import (
    ChatMessage,
    ChatMessageRole,
    ChatSession,
    Hub,
    HubMembership,
    HubRole,
    NotFoundReason,
    QuestionEnd,
    QuestionRecord,
    User,
)
from course_work.routers.chat import _stream_chat_response
from course_work.services.ai.factory import get_embedding, get_llm
from measurement.not_found import KINDS, Question, load_questions
from measurement.word_search import CachingQuotaWaitingEmbedding, Unusable, indexed_corpus

SCRATCH_DATABASE = "whole_way_measurement"


def _right(question: Question, record: QuestionRecord) -> bool:
    """Answered for a question that has an answer, "not found" for the other two kinds."""
    return record.end == (QuestionEnd.answered if question.kind == "answered" else QuestionEnd.not_found)


def _by_the_limit(record: QuestionRecord) -> bool:
    """Whether the closeness limit ended the question: it ended "not found" and no model was asked."""
    return record.end == QuestionEnd.not_found and record.model is None


def _end(record: QuestionRecord) -> str:
    if record.end != QuestionEnd.not_found:
        return record.end.value
    return f"not found, {record.reason.value}, by the {'limit' if _by_the_limit(record) else 'model'}"


def report(results: list[tuple[Question, QuestionRecord]], limit: float | None) -> str:
    """The share of right ends of each kind and who ended the "not found" ones, the reasons the model gave by kind,
    then every question that ended wrongly."""
    lines = [f"Closeness limit: {'none, the answering model alone decides' if limit is None else limit}"]
    lines.append(f"{'kind':<12}{'right end':<12}{'not found by the limit':>22}{'by the model':>14}")
    for kind in KINDS:
        records = [(q, r) for q, r in results if q.kind == kind]
        if not records:
            continue
        right = sum(_right(q, r) for q, r in records)
        share = f"{f'{right}/{len(records)}':>5} {round(100 * right / len(records)):3d}%"
        by_limit = sum(_by_the_limit(r) for _, r in records)
        by_model = sum(r.end == QuestionEnd.not_found for _, r in records) - by_limit
        lines.append(f"{kind:<12}{share:<12}{by_limit:>22}{by_model:>14}")
    lines += ["", "The reason the model gave, by the kind the question was written as:"]
    lines.append(f"{'kind':<12}{'unrelated':>9}{'unanswered':>12}")
    for kind in KINDS:
        given = [r.reason for q, r in results if q.kind == kind and r.end == QuestionEnd.not_found and r.model]
        unrelated, unanswered = given.count(NotFoundReason.unrelated), given.count(NotFoundReason.unanswered)
        lines.append(f"{kind:<12}{unrelated:>9}{unanswered:>12}")
    lines += ["", "Ended wrongly:"]
    lines += [f"  [{q.kind}] {q.question}: {_end(r)}" for q, r in results if not _right(q, r)]
    return "\n".join(lines)


async def ask(index, sessions, hub: Hub, asker: User, question: str) -> QuestionRecord:
    """Ask `question` as the first question of a new chat session, as the server does; returns its question record."""
    asked_at = datetime.now(UTC)
    async with sessions() as session:
        chat = ChatSession(hub_id=hub.id, user_id=asker.id, title=question[:100])
        session.add(chat)
        await session.flush()
        message = ChatMessage(session_id=chat.id, role=ChatMessageRole.user, content=question)
        session.add(message)
        await session.commit()
        # The pages are not needed: whether an answer may go on asks only for the membership and the archive.
        async for _ in _stream_chat_response(index, session, HubAccess(session, None, asker), chat, message, asked_at):
            pass
        return await session.scalar(
            select(QuestionRecord).where(QuestionRecord.asked_at == asked_at, QuestionRecord.question == question)
        )


async def _measure(model, questions: list[Question]) -> list[tuple[Question, QuestionRecord]]:
    """Ask `questions` over the corpus, each by the same member of its hub, in a scratch database dropped after."""
    async with indexed_corpus(model, SCRATCH_DATABASE) as (index, sessions, hub, _):
        async with sessions() as session:
            asker = User(email="asker@measurement.invalid", password_hash="-")
            session.add(asker)
            await session.flush()
            session.add(HubMembership(hub_id=hub.id, user_id=asker.id, role=HubRole.viewer))
            await session.commit()
        return [(question, await ask(index, sessions, hub, asker, question.question)) for question in questions]


def main(argv: list[str] | None = None) -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    parser = argparse.ArgumentParser(prog="python -m measurement.not_found.whole_way")
    parser.add_argument(
        "limit", nargs="?", type=float, help="the closeness limit part one printed; without it the model alone decides"
    )
    limit = parser.parse_args(argv).limit
    model = get_embedding()
    if model is None:
        print(
            "No embedding model is configured, so nothing was measured: "
            "set WIKI_AI_EMBEDDING_PROVIDER and WIKI_AI_EMBEDDING_MODEL (see .env.example).",
            file=sys.stderr,
        )
        return 1
    if get_llm() is None:
        print(
            "No answering model is configured, so nothing was measured: "
            "set WIKI_AI_LLM_PROVIDER and WIKI_AI_LLM_MODEL (see .env.example).",
            file=sys.stderr,
        )
        return 1
    settings = get_settings()
    # The server reads the limit from the settings at every question; the run's own replaces the one of `.env`.
    settings.ai_embedding_closeness_limit = limit
    print(f"Embedding model: {settings.ai_embedding_provider} {settings.ai_embedding_model}")
    print(f"Answering model: {settings.ai_llm_provider} {settings.ai_llm_model}")
    try:
        results = asyncio.run(_measure(CachingQuotaWaitingEmbedding(model), load_questions()))
    except Unusable as unusable:
        print(f"Nothing was measured: {unusable}.", file=sys.stderr)
        return 1
    # The Lithuanian questions, also when the output goes to a file on Windows, whose default would lose the paid run.
    sys.stdout.reconfigure(encoding="utf-8")
    print(report(results, limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
