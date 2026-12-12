"""Part two of the "not found" measurement: every question the whole way, with a real answering model.

Run by hand, with the embedding and answering models it names, those of the
development setup's Ollama (`measurement.word_search.PROVIDER`), the reranking
and checking models of its TEI services, and the relevance limit part one
(`relevance_limit`) printed (leave it out to measure the answering model alone):

    uv run python -m measurement.not_found.whole_way 0.25

For the cloud model the thesis reports beside the local one, name an Anthropic model and the file holding its key:

    uv run python -m measurement.not_found.whole_way 0.25 --anthropic claude-sonnet-5-5 --key-file secrets/anthropic.key --no-temperature

Another model of the local Ollama, fetched into it first, answers with `--ollama qwen3:8b`.

`--no-temperature` for a model that refuses one, as `takes_no_temperature` in providers.toml. Then the questions, with the passages found for them, go to Anthropic; the embedding model stays the local one.

It calls the answering model once for every question the limit does not end.
It loads the corpus of the word search measurement into the scratch database
`whole_way_measurement` on the Postgres of WIKI_DATABASE_URL and asks
every question as the first question of a chat session of its own, through the
server's own steps (`answer_question`): the relevance limit, then the
answering model and the answer built from quotes. How each question ended is read from its question
record. The scratch database is dropped at the end; the working database is
never touched.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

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
from course_work.services.rag.answering import answer_question
from course_work.services.ai.factory import Use, build_client
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import Model, Provider
from measurement.not_found import KINDS, Question, load_questions
from measurement.word_search import EMBEDDING_MODEL, PROVIDER, Unusable, embedding_model, indexed_corpus

SCRATCH_DATABASE = "whole_way_measurement"
# The answering model the measurement is made with, named here so that its numbers say what made them: the default
# answering model of the development setup, beside the embedding model of the word search measurement.
ANSWERING_MODEL = Model("qwen3:4b-instruct", "answering", default=True)


def provider(answering: str = ANSWERING_MODEL.name) -> Provider:
    """The provider of both models, its answering model the one named `answering` (the measurement's own when left
    out)."""
    return replace(PROVIDER, models=(EMBEDDING_MODEL, replace(ANSWERING_MODEL, name=answering)))


def cloud_provider(model: str, key_file: Path | None, takes_no_temperature: bool = False) -> Provider:
    """Anthropic with the answering model `model`, its key in `key_file`: the cloud model of the comparison. A model
    that refuses a temperature is declared so, as on its entry in providers.toml."""
    return Provider(
        name="anthropic",
        kind="anthropic",
        address=None,
        location="cloud",
        key=key_file and key_file.read_text(encoding="utf-8").strip(),
        models=(Model(model, "answering", takes_no_temperature=takes_no_temperature),),
    )


def _right(question: Question, record: QuestionRecord) -> bool:
    """Answered for a question that has an answer, "not found" for the other two kinds."""
    if question.kind == "answered":
        return record.end.answered_whole
    return record.end == QuestionEnd.not_found


def _by_the_limit(record: QuestionRecord) -> bool:
    """Whether the relevance limit ended the question: it ended "not found" and no model was asked."""
    return record.end == QuestionEnd.not_found and record.model is None


def _end(record: QuestionRecord) -> str:
    if record.end != QuestionEnd.not_found:
        return record.end.value
    return f"not found, {record.reason.value}, by the {'limit' if _by_the_limit(record) else 'model'}"


def report(results: list[tuple[Question, QuestionRecord]], limit: float | None) -> str:
    """The share of right ends of each kind and who ended the "not found" ones, the reasons the model gave by kind,
    then every question that ended wrongly."""
    lines = [f"Relevance limit: {'none, the answering model alone decides' if limit is None else limit}"]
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


async def ask(index, model_giver: ModelGiver, sessions, hub: Hub, asker: User, question: str) -> QuestionRecord:
    """Ask `question` as the first question of a new chat session, as the server does; returns its question record."""
    asked_at = datetime.now(UTC)
    async with sessions() as session:
        chat_session = ChatSession(hub_id=hub.id, user_id=asker.id, title=question[:100])
        session.add(chat_session)
        await session.flush()
        message = ChatMessage(session_id=chat_session.id, role=ChatMessageRole.user, content=question)
        session.add(message)
        await session.commit()
        # The pages are not needed: whether an answer may go on asks only for the membership, the archive and the
        # embedding model.
        access = HubAccess(session, None, asker, model_giver)
        answered = answer_question(
            session, chat_session, message, search_index=index, model_giver=model_giver, hub_access=access, asked_at=asked_at
        )
        async for _ in answered:
            pass
        return await session.scalar(
            select(QuestionRecord).where(QuestionRecord.asked_at == asked_at, QuestionRecord.question == question)
        )


async def a_member(sessions, hub: Hub) -> User:
    """A new member of `hub`, who asks every question of a measurement."""
    async with sessions() as session:
        asker = User(email="asker@measurement.invalid", password_hash="-")
        session.add(asker)
        await session.flush()
        session.add(HubMembership(hub_id=hub.id, user_id=asker.id, role=HubRole.viewer))
        await session.commit()
    return asker


async def _measure(
    model, answering, limit: float | None, questions: list[Question], answering_name: str = ANSWERING_MODEL.name
) -> list[tuple[Question, QuestionRecord]]:
    """Ask `questions` over the corpus, each by the same member of its hub, in a scratch database dropped after, with
    the embedding model `model`, the reranking model of the relevance limit `limit` and the answering model
    `answering`, registered as `answering_name`."""
    corpus = indexed_corpus(
        model, SCRATCH_DATABASE, provider=provider(answering_name), answering=answering, relevance_limit=limit
    )
    async with corpus as (index, model_giver, sessions, hub, _):
        asker = await a_member(sessions, hub)
        return [
            (question, await ask(index, model_giver, sessions, hub, asker, question.question)) for question in questions
        ]


def main(argv: list[str] | None = None) -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    parser = argparse.ArgumentParser(prog="python -m measurement.not_found.whole_way")
    parser.add_argument(
        "limit", nargs="?", type=float, help="the relevance limit part one printed; without it the model alone decides"
    )
    parser.add_argument("--anthropic", metavar="MODEL", help="answer with this Anthropic model instead of the local one")
    parser.add_argument("--key-file", type=Path, help="the file holding the Anthropic key (with --anthropic)")
    parser.add_argument(
        "--no-temperature", action="store_true", help="the Anthropic model refuses a temperature: send none"
    )
    parser.add_argument(
        "--ollama", metavar="MODEL", help=f"answer with this model of the local Ollama instead of {ANSWERING_MODEL.name}"
    )
    arguments = parser.parse_args(argv)
    if arguments.ollama and arguments.anthropic:
        parser.error("--ollama and --anthropic exclude each other")
    if bool(arguments.anthropic) != bool(arguments.key_file):
        parser.error("--anthropic and --key-file go together")
    if arguments.key_file and not arguments.key_file.is_file():
        parser.error(f"no key file {arguments.key_file}")
    limit = arguments.limit
    model = embedding_model()
    if arguments.anthropic:
        cloud = cloud_provider(arguments.anthropic, arguments.key_file, arguments.no_temperature)
        print(f"Answering model: {arguments.anthropic} of {cloud.name} (cloud)")
        answering = build_client(cloud, arguments.anthropic, Use.answering)
        name = ANSWERING_MODEL.name
    else:
        name = arguments.ollama or ANSWERING_MODEL.name
        print(f"Answering model: {name} of {PROVIDER.name} at {PROVIDER.address}")
        answering = build_client(provider(name), name, Use.answering)
    try:
        results = asyncio.run(_measure(model, answering, limit, load_questions(), name))
    except Unusable as unusable:
        print(f"Nothing was measured: {unusable}.", file=sys.stderr)
        return 1
    # The Lithuanian questions, also when the output goes to a file on Windows, whose default would lose the paid run.
    sys.stdout.reconfigure(encoding="utf-8")
    print(report(results, limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
