"""Part one of the "not found" measurement: the relevance limit to enter for the reranking model.

Run by hand, with the embedding model of the word search measurement (`EMBEDDING_MODEL` of `PROVIDER` there) and the
reranking model of the development setup's TEI service (`TEI_PROVIDERS` there):

    uv run python -m measurement.not_found.relevance_limit

It loads the corpus of the word search measurement into the scratch database
`relevance_limit_measurement` on the Postgres of WIKI_DATABASE_URL, and for every
kept question, in English and Lithuanian, searches it and has the reranking model
score the sentences of the passages found, as the first question of a chat session
is searched and scored. It prints each question's best score; then, for each
candidate limit, the share of questions it ends rightly (those without an answer
in the corpus, unrelated or unanswered) and wrongly (those with one), per language;
then the highest limit that ends no question with an answer. It calls no answering
model, so the same corpus and models give the same numbers. The scratch database
is dropped at the end; the working database is never touched.
"""

from __future__ import annotations

import asyncio
import math
import sys
from itertools import repeat

from course_work.services.assistant_settings import SENTENCES_GIVEN
from course_work.services.rag.ai_retrieval import below_the_relevance_limit
from course_work.services.rag.quotes import sentences_given
from measurement.not_found import Question, load_questions
from measurement.word_search import TEI_PROVIDERS, Unusable, embedding_model, indexed_corpus

SCRATCH_DATABASE = "relevance_limit_measurement"
LANGUAGES = ("en", "lt")
# The limits whose ends are printed; the reranking model's scores run from 0 to 1, most unrelated ones close to 0.
CANDIDATES = (0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


def the_limit(answered: list[float | None]) -> float:
    """The highest limit, in four decimals, that ends none of the questions with an answer, whose best scores are
    `answered`."""
    if any(best is None for best in answered):
        raise Unusable("a question with an answer found no sentence at all")
    return math.floor(round(min(answered) * 10_000, 6)) / 10_000


def report(results: list[tuple[Question, float | None]], candidates: tuple[float, ...] = CANDIDATES) -> str:
    """Every question with its best score, then the shares each candidate limit ends rightly and wrongly per language,
    then the limit to enter."""

    def share(ended: int, of: int) -> str:
        return f"{ended}/{of} {round(100 * ended / of):3d}%" if of else "-"

    lines = [f"{'kind':<12}{'lang':<6}{'best':>6}  question"]
    for question, best in results:
        score = "-" if best is None else f"{best:.4f}"
        lines.append(f"{question.kind:<12}{question.language:<6}{score:>6}  {question.question}")
    lines += [
        "",
        "Questions each candidate limit ends, rightly (no answer in the corpus) and wrongly (an answer in it):",
        (f"{'limit':>6}  " + "".join(f"{f'{lang} rightly':<14}{f'{lang} wrongly':<14}" for lang in LANGUAGES)).rstrip(),
    ]
    for limit in candidates:
        cells = []
        for language in LANGUAGES:
            for answered in (False, True):
                of = [best for q, best in results if q.language == language and (q.kind == "answered") == answered]
                cells.append(share(sum(below_the_relevance_limit(best, limit) for best in of), len(of)))
        lines.append((f"{limit:>6.2f}  " + "".join(f"{cell:<14}" for cell in cells)).rstrip())
    limit = the_limit([best for question, best in results if question.kind == "answered"])
    lines += [
        "",
        f"Highest limit that ends no question with an answer: limit = {limit:.4f}, on the reranking model's entry in "
        "providers.toml",
    ]
    return "\n".join(lines)


async def _measure(model, questions: list[Question]) -> list[tuple[Question, float | None]]:
    """Each of `questions` with the best score of the sentences found for it, as for the first question of a chat
    session (`answer_question`); None when none was found."""
    # The wiki's default: the scratch database sets none.
    count = SENTENCES_GIVEN
    async with indexed_corpus(model, SCRATCH_DATABASE) as (index, model_giver, _, hub, _):
        reranking = model_giver.reranking_model().model
        results = []
        for question in questions:
            found = await index.search(question.question, [hub.id])
            # The sources go only with the quotes, which nothing here shows.
            given = await sentences_given(reranking, question.question, found, repeat(None), count)
            results.append((question, given[0].score if given else None))
        return results


def main() -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    # The Lithuanian questions, also when the output goes to a file on Windows, whose default encoding has no ą or š.
    sys.stdout.reconfigure(encoding="utf-8")
    model = embedding_model()
    reranking = TEI_PROVIDERS[0]
    print(f"Reranking model: {reranking.models[0].name} of {reranking.name} at {reranking.address}")
    try:
        print(report(asyncio.run(_measure(model, load_questions()))))
    except Unusable as unusable:
        print(f"Nothing was measured: {unusable}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
