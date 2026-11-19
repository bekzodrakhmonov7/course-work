"""Part one of the "not found" measurement: the closeness limit to enter for an embedding model.

Run by hand, with the embedding model from the usual settings (`.env`):

    uv run python -m measurement.not_found.closeness_limit

It loads the corpus of the word search measurement into the scratch database
`closeness_limit_measurement` on the Postgres of WIKI_DATABASE_URL, searches
every question as the first question of a chat session is searched, and prints
for each the smallest distance of the meaning list and whether word search found
anything. Then it prints the strictest closeness limit that ends none of the
questions with an answer, and the share of each kind of question it ends. It
calls no answering model, so the same corpus and embedding model give the same
numbers. The scratch database is dropped at the end; the working database is
never touched.
"""

from __future__ import annotations

import asyncio
import sys

from course_work.config import get_settings
from course_work.services.ai.factory import get_embedding
from course_work.services.search_index import Found
from measurement.not_found import KINDS, Question, load_questions
from measurement.word_search import CachingQuotaWaitingEmbedding, Unusable, indexed_corpus

SCRATCH_DATABASE = "closeness_limit_measurement"
STEP = 0.0001  # the limit is printed, and entered, with four decimals


def the_limit(answered: list[Found]) -> float:
    """The strictest closeness limit, in steps of STEP, that ends none of the questions with an answer.

    Whether a limit ends a question is the server's rule, `Found.beyond`.
    """
    limit = 0.0
    for found in answered:  # the limit only grows, so a question it spared earlier stays spared
        if found.beyond(limit):
            if found.nearest is None:
                raise Unusable("a question with an answer found no passage at all")
            limit = round(found.nearest, 4)
            if found.beyond(limit):
                limit = round(limit + STEP, 4)
    return limit


def report(results: list[tuple[Question, Found]]) -> str:
    """Every question with what its search found, then the limit to enter and the share of each kind it ends."""
    limit = the_limit([found for question, found in results if question.kind == "answered"])
    lines = [f"{'kind':<12}{'lang':<6}{'nearest':>7}  {'words':<7}{'ended':<7}question"]
    for question, found in results:
        words, ended = "yes" if found.by_words else "no", "ended" if found.beyond(limit) else ""
        nearest = f"{found.nearest:7.4f}"
        lines.append(f"{question.kind:<12}{question.language:<6}{nearest}  {words:<7}{ended:<7}{question.question}")
    lines += ["", f"Closeness limit to enter: WIKI_AI_EMBEDDING_CLOSENESS_LIMIT={limit:.4f}", "Questions it ends:"]
    for kind in KINDS:
        of_kind = [found for question, found in results if question.kind == kind]
        if of_kind:
            ended = sum(found.beyond(limit) for found in of_kind)
            lines.append(f"  {kind:<14}{f'{ended}/{len(of_kind)}':>5}  {round(100 * ended / len(of_kind)):3d}%")
    return "\n".join(lines)


async def _measure(model, questions: list[Question]) -> list[tuple[Question, Found]]:
    """Ask `questions` over the corpus as the first question of a chat session is searched (`retrieve_context`)."""
    async with indexed_corpus(model, SCRATCH_DATABASE) as (index, _, hub, _):
        return [(question, await index.search(question.question, [hub.id])) for question in questions]


def main() -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    model = get_embedding()
    if model is None:
        print(
            "No embedding model is configured, so nothing was measured: "
            "set WIKI_AI_EMBEDDING_PROVIDER and WIKI_AI_EMBEDDING_MODEL (see .env.example).",
            file=sys.stderr,
        )
        return 1
    settings = get_settings()
    print(f"Embedding model: {settings.ai_embedding_provider} {settings.ai_embedding_model}")
    try:
        print(report(asyncio.run(_measure(CachingQuotaWaitingEmbedding(model), load_questions()))))
    except Unusable as unusable:
        print(f"Nothing was measured: {unusable}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
