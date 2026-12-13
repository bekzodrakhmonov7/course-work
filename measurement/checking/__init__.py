"""The measurement of the checking limit: how well the checking model tells a sentence that follows from its quote
from one that does not, in English and Lithuanian (docs/adr/0023, step 3).

Its pairs, in `pairs.toml`, are sentences of the evaluation's fixture pages (`evaluation/fixture`), each the premise of
a faithful sentence and of sentences distorted from it: a number changed, a negation, or an obligation changed. The
checking model was not trained on Lithuanian, which it reads by transfer alone, so the two languages are reported apart.
The script is `checking_limit`.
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


def load_pairs() -> list[Pair]:
    """The pairs of `pairs.toml`, in its order, each of its premises giving every sentence written from it."""
    with (Path(__file__).parent / "pairs.toml").open("rb") as file:
        quotes = tomllib.load(file)["quotes"]
    return [
        Pair(quote["language"], quote["source"], kind, quote["premise"], hypothesis)
        for quote in quotes
        for kind in KINDS
        for hypothesis in quote.get(kind, [])
    ]
