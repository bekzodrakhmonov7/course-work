"""The checking limit to enter for the checking model.

Run by hand, with the checking model of the development setup's TEI service (`TEI_PROVIDERS` of the word search
measurement):

    uv run python -m measurement.checking.checking_limit

It has the checking model give the entailment probability of every pair of `pairs.toml`, its quote the premise and
the sentence written from it the hypothesis, as an answer's sentence is checked. It prints each pair's probability;
then, for each candidate limit, per language, how many distorted sentences it removes (caught) and how many correct
ones (lost); then the highest limit that loses no correct sentence, per language and for both. It calls no other model
and needs no database, so the same model gives the same numbers.
"""

from __future__ import annotations

import asyncio
import math
import sys

from course_work.services.ai.tei import CheckingClient, ModelUnreachable
from measurement.checking import Pair, PairOfSeveralQuotes, load_pairs
from measurement.word_search import TEI_PROVIDERS

LANGUAGES = ("en", "lt")
# How many quotes a sentence of the group of several quotes names: the instructions to the answering model allow a
# sentence at most three.
NUMBERS_OF_QUOTES = (2, 3)
# The limits whose removals are printed; the probabilities run from 0 to 1.
CANDIDATES = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)


def the_limit(correct: list[float]) -> float:
    """The highest limit, in four decimals, that removes none of the correct sentences, whose probabilities are
    `correct`: a sentence is removed below the limit."""
    return math.floor(round(min(correct) * 10_000, 6)) / 10_000


def _removals(columns: list[tuple[str, list[tuple[str, float]]]], candidates: tuple[float, ...]) -> list[str]:
    """A line of titles, then a line per candidate limit: for each of `columns`, a title and the kinds and
    probabilities of its pairs, the distorted sentences the limit removes (caught) and the correct ones (lost)."""

    def share(removed: int, of: int) -> str:
        return f"{removed}/{of} {round(100 * removed / of):3d}%" if of else "-"

    lines = [(f"{'limit':>6}  " + "".join(f"{f'{title} caught':<14}{f'{title} lost':<14}" for title, _ in columns)).rstrip()]
    for limit in candidates:
        cells = []
        for _, pairs in columns:
            for correct in (False, True):
                of = [p for kind, p in pairs if (kind == "correct") == correct]
                cells.append(share(sum(p < limit for p in of), len(of)))
        lines.append((f"{limit:>6.2f}  " + "".join(f"{cell:<14}" for cell in cells)).rstrip())
    return lines


def report(
    results: list[tuple[Pair, float]],
    several: list[tuple[PairOfSeveralQuotes, float]] = (),
    candidates: tuple[float, ...] = CANDIDATES,
) -> str:
    """Every pair of one quote with its probability, then per language the distortions each candidate limit catches
    and the correct sentences it loses, then the limit to enter. After it and apart, the pairs of `several` quotes: each
    with its probability, then the same counts per number of quotes and language; the limit is chosen without them."""
    lines = [f"{'kind':<12}{'lang':<6}{'prob':>6}  hypothesis (premise)"]
    for pair, probability in results:
        lines.append(f"{pair.kind:<12}{pair.language:<6}{probability:.4f}  {pair.hypothesis} ({pair.premise})")
    lines += ["", "Sentences each candidate limit removes: distortions caught, and correct sentences lost:"]
    lines += _removals(
        [(lang, [(pair.kind, p) for pair, p in results if pair.language == lang]) for lang in LANGUAGES], candidates
    )

    def correct(*languages: str) -> list[float]:
        return [p for pair, p in results if pair.kind == "correct" and pair.language in languages]

    per_language = ", ".join(f"{lang} {the_limit(correct(lang)):.4f}" for lang in LANGUAGES if correct(lang))
    lines += [
        "",
        f"Highest limit that loses no correct sentence: {per_language}; both: limit = "
        f"{the_limit(correct(*LANGUAGES)):.4f}, as the checking limit on the providers page",
    ]
    if several:
        lines += [
            "",
            "Pairs of several quotes, by number of quotes and language; they take no part in the limit:",
            f"{'quotes':<8}{'kind':<12}{'lang':<6}{'prob':>6}  hypothesis (premise)",
        ]
        for pair, probability in several:
            lines.append(
                f"{len(pair.quotes):<8}{pair.kind:<12}{pair.language:<6}{probability:.4f}  "
                f"{pair.hypothesis} ({pair.premise})"
            )
        lines += [
            "",
            "Sentences of several quotes each candidate limit removes: distortions caught, and correct sentences lost:",
        ]
        lines += _removals(
            [
                (
                    f"{quotes} {lang}",
                    [(pair.kind, p) for pair, p in several if (len(pair.quotes), pair.language) == (quotes, lang)],
                )
                for quotes in NUMBERS_OF_QUOTES
                for lang in LANGUAGES
            ],
            candidates,
        )
    return "\n".join(lines)


async def _measure(model: CheckingClient, pairs: list[Pair]) -> list[tuple[Pair, float]]:
    """Each of `pairs` with the entailment probability the checking model gives it."""
    probabilities = await model.entailment([(pair.premise, pair.hypothesis) for pair in pairs])
    return list(zip(pairs, probabilities))


def main() -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    # The Lithuanian sentences, also when the output goes to a file on Windows, whose default encoding has no ą or š.
    sys.stdout.reconfigure(encoding="utf-8")
    provider = next(p for p in TEI_PROVIDERS if p.models[0].purpose == "verification")
    name = provider.models[0].name
    print(f"Checking model: {name} of {provider.name} at {provider.address}")
    try:
        print(report(asyncio.run(_measure(CheckingClient(provider.address, name), load_pairs()))))
    except ModelUnreachable as unreachable:
        print(f"Nothing was measured: {unreachable}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
