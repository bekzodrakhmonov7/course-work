"""The measurement of "not found", over the corpus of the word search measurement (`measurement.word_search`).

It asks 70 questions of three kinds: the 30 of the word search measurement, which
have an answer in the corpus, and the 40 of `questions.toml`, which have none.
Part one, `relevance_limit`, measures the relevance limit from the reranking model's scores alone.
Part two, `whole_way`, asks every question the whole way, with a real answering model.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from measurement import word_search

KINDS = ("answered", "unrelated", "unanswered")


@dataclass(frozen=True)
class Question:
    kind: str  # one of KINDS
    language: str  # "en" or "lt"
    question: str
    document: str | None = None  # the corpus document that answers it, or whose subject it shares; None when unrelated


def load_questions() -> list[Question]:
    """The questions with an answer, then those of `questions.toml` in its order."""
    with_answer = [Question("answered", q.language, q.question, q.document) for q in word_search.load_questions()]
    with (Path(__file__).parent / "questions.toml").open("rb") as file:
        return with_answer + [Question(**question) for question in tomllib.load(file)["questions"]]
