"""The measurement of the checking limit: how well the checking model tells a sentence that follows from its quote
from one that does not, in English and Lithuanian (docs/adr/0023, step 3).

Its pairs, in `pairs.toml`, are sentences of the evaluation's fixture pages (`evaluation/fixture`), each the premise of
a faithful sentence and of sentences distorted from it: a number changed, a negation, or an obligation changed. The
checking model was not trained on Lithuanian, which it reads by transfer alone, so the two languages are reported apart.
The script is `checking_limit`.

A group of its own holds the pairs of several quotes: a sentence that names two or three quotes, whose premise is those
quotes joined as the assistant joins the quotes a sentence names. It shows how the checking model judges such a
sentence, and takes no part in the checking limit.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

# "correct": the sentence follows from its premise; any other: it is distorted from a correct one in that way.
KINDS = ("correct", "number", "negation", "obligation")


@dataclass(frozen=True)
class Pair:
    language: str  # "en" or "lt"
    source: str  # the fixture page the premise is a sentence of, as "P2-04"
    kind: str  # one of KINDS
    premise: str  # the quote, word for word
    hypothesis: str  # the sentence written from it


@dataclass(frozen=True)
class Quote:
    """A quote of a pair of several quotes: a sentence of the current version of a fixture page."""

    source: str  # the fixture page it is a sentence of, as "P2-04"
    text: str  # the sentence, word for word


@dataclass(frozen=True)
class PairOfSeveralQuotes:
    """A sentence that names two or three quotes, and those quotes: a pair of the group that takes no part in the
    checking limit."""

    language: str  # "en" or "lt"
    kind: str  # one of KINDS
    quotes: tuple[Quote, ...]  # two or three, in the order the sentence names them
    hypothesis: str  # the sentence written from them taken together

    @property
    def premise(self) -> str:
        """The quotes as the checking model is given them: joined as the assistant joins the quotes a sentence names
        (`Answer` of `course_work.services.rag.quotes`), in the order named with one space between."""
        return " ".join(quote.text for quote in self.quotes)


def _tables(name: str) -> list[dict]:
    """The tables of `pairs.toml` under `name`, in its order."""
    with (Path(__file__).parent / "pairs.toml").open("rb") as file:
        return tomllib.load(file)[name]


def load_pairs() -> list[Pair]:
    """The pairs of one quote of `pairs.toml`, in its order, each of its premises giving every sentence written from
    it."""
    return [
        Pair(quote["language"], quote["source"], kind, quote["premise"], hypothesis)
        for quote in _tables("quotes")
        for kind in KINDS
        for hypothesis in quote.get(kind, [])
    ]


def load_pairs_of_several_quotes() -> list[PairOfSeveralQuotes]:
    """The pairs of several quotes of `pairs.toml`, in its order, each of its sets of quotes giving every sentence
    written from it."""
    return [
        PairOfSeveralQuotes(
            several["language"], kind, tuple(Quote(q["source"], q["text"]) for q in several["quotes"]), hypothesis
        )
        for several in _tables("several_quotes")
        for kind in KINDS
        for hypothesis in several.get(kind, [])
    ]
