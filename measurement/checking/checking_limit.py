"""The checking limit to enter for the checking model.

Run by hand, with the checking model of the development setup's TEI service (`TEI_PROVIDERS` of the word search
measurement):

    uv run python -m measurement.checking.checking_limit

It has the checking model give the entailment probability of every pair of `pairs.toml`, its quote the premise and
the sentence written from it the hypothesis, as an answer's sentence is checked. It prints each pair's probability;
then, for each candidate limit, per language, how many distorted sentences it removes (caught) and how many correct
ones (lost); then the highest limit that loses no correct sentence, per language and for both. It calls no other model
and needs no database, so the same model gives the same numbers.

After the limit, and taking no part in it, comes the group of the pairs of several quotes, whose premise is two or
three quotes joined as the assistant joins the quotes a sentence names: each pair's probability, then the same counts
per number of quotes and language.

Every pair is asked alone, as the assistant asks of one sentence, so a pair the checking model refuses, as it does a
premise longer than it reads, costs that pair only: it is printed as refused and counted nowhere.
"""

from __future__ import annotations

import asyncio
import math
import sys
from collections.abc import Sequence

import httpx

from course_work.services.ai.tei import CheckingClient, ModelUnreachable
from measurement.checking import Pair, PairOfSeveralQuotes, load_pairs, load_pairs_of_several_quotes
from measurement.word_search import TEI_PROVIDERS

LANGUAGES = ("en", "lt")
# How many quotes a sentence of the group of several quotes names: the instructions to the answering model allow a
# sentence at most three.
NUMBERS_OF_QUOTES = (2, 3)
# The limits whose removals are printed; the probabilities run from 0 to 1.
CANDIDATES = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)

# The entailment probability of a pair; None for a pair the checking model refused.
type Probability = float | None


def the_limit(correct: list[float]) -> float:
    """The highest limit, in four decimals, that removes none of the correct sentences, whose probabilities are
    `correct`: a sentence is removed below the limit."""
    return math.floor(round(min(correct) * 10_000, 6)) / 10_000


def _probability(probability: Probability) -> str:
    """The column of a pair's probability, as wide for a refused pair as for a measured one."""
    return "refused " if probability is None else f"{probability:.4f}  "


def _removals(columns: list[tuple[str, list[tuple[str, Probability]]]], candidates: tuple[float, ...]) -> list[str]:
    """A line of titles, then a line per candidate limit: for each of `columns`, a title with the kinds and
    probabilities of its pairs, the distorted sentences the limit removes (caught) and the correct ones (lost), of
    those that were measured."""

    def share(removed: int, of: int) -> str:
        return f"{removed}/{of} {round(100 * removed / of):3d}%" if of else "-"

    titles = "".join(f"{f'{title} caught':<14}{f'{title} lost':<14}" for title, _ in columns)
    lines = [(f"{'limit':>6}  " + titles).rstrip()]
    for limit in candidates:
        cells = []
        for _, pairs in columns:
            for correct in (False, True):
                of = [p for kind, p in pairs if p is not None and (kind == "correct") == correct]
                cells.append(share(sum(p < limit for p in of), len(of)))
        lines.append((f"{limit:>6.2f}  " + "".join(f"{cell:<14}" for cell in cells)).rstrip())
    return lines


def report(
    results: Sequence[tuple[Pair, Probability]],
    several: Sequence[tuple[PairOfSeveralQuotes, Probability]] = (),
    candidates: tuple[float, ...] = CANDIDATES,
) -> str:
    """Every pair of one quote with its probability, then per language the distortions each candidate limit catches
    and the correct sentences it loses, then the limit to enter. After it and apart, the pairs of `several` quotes: each
    with its probability, then the same counts per number of quotes and language; the limit is chosen without them. A
    pair whose probability is None was refused by the checking model: it is named so and counted in no table and no
    limit, and the last line says how many there are."""
    lines = [f"{'kind':<12}{'lang':<6}{'prob':>6}  hypothesis (premise)"]
    for pair, probability in results:
        lines.append(f"{pair.kind:<12}{pair.language:<6}{_probability(probability)}{pair.hypothesis} ({pair.premise})")
    lines += ["", "Sentences each candidate limit removes: distortions caught, and correct sentences lost:"]
    lines += _removals(
        [(lang, [(pair.kind, p) for pair, p in results if pair.language == lang]) for lang in LANGUAGES], candidates
    )

    def correct(*languages: str) -> list[float]:
        return [p for pair, p in results if p is not None and pair.kind == "correct" and pair.language in languages]

    lines.append("")
    if correct(*LANGUAGES):
        per_language = ", ".join(f"{lang} {the_limit(correct(lang)):.4f}" for lang in LANGUAGES if correct(lang))
        lines.append(
            f"Highest limit that loses no correct sentence: {per_language}; both: limit = "
            f"{the_limit(correct(*LANGUAGES)):.4f}, as the checking limit on the providers page"
        )
    else:
        lines.append("No limit to enter: no correct sentence of one quote was measured")
    if several:
        lines += [
            "",
            "Pairs of several quotes, by number of quotes and language; they take no part in the limit:",
            f"{'quotes':<8}{'kind':<12}{'lang':<6}{'prob':>6}  hypothesis (premise)",
        ]
        for pair, probability in several:
            lines.append(
                f"{len(pair.quotes):<8}{pair.kind:<12}{pair.language:<6}{_probability(probability)}"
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
    probabilities = [p for _, p in (*results, *several)]
    if refused := probabilities.count(None):
        lines += [
            "",
            f"Refused by the checking model, and so in no table and no limit above: {refused} of "
            f"{len(probabilities)} pairs",
        ]
    return "\n".join(lines)


def _refused(unreachable: ModelUnreachable) -> bool:
    """Whether the service of the checking model answered the request and refused it, with a status from 400 to 499 as
    TEI gives an input longer than the model reads, rather than gave no answer. The client raises `ModelUnreachable`
    for both; what the service answered is the error it raised it from, kept as its context."""
    answer = unreachable.__context__
    return isinstance(answer, httpx.HTTPStatusError) and answer.response.is_client_error


async def _measure[P: (Pair, PairOfSeveralQuotes)](
    model: CheckingClient, pairs: list[P]
) -> list[tuple[P, Probability]]:
    """Each of `pairs` with the entailment probability the checking model gives it, None where the model refused it.
    Each pair is a request of its own, as the assistant's is for one sentence: TEI refuses a request whole, so a pair
    it refuses would otherwise take the pairs sent with it. A service that does not answer still raises
    `ModelUnreachable`."""
    results: list[tuple[P, Probability]] = []
    for pair in pairs:
        try:
            [probability] = await model.entailment([(pair.premise, pair.hypothesis)])
        except ModelUnreachable as unreachable:
            if not _refused(unreachable):
                raise
            probability = None
        results.append((pair, probability))
    return results


def main() -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    # The Lithuanian sentences, also when the output goes to a file on Windows, whose default encoding has no ą or š.
    sys.stdout.reconfigure(encoding="utf-8")
    provider = next(p for p in TEI_PROVIDERS if p.models[0].purpose == "verification")
    name = provider.models[0].name
    print(f"Checking model: {name} of {provider.name} at {provider.address}")
    model = CheckingClient(provider.address, name)
    try:
        results = asyncio.run(_measure(model, load_pairs()))
        several = asyncio.run(_measure(model, load_pairs_of_several_quotes()))
    except ModelUnreachable as unreachable:
        print(f"Nothing was measured: {unreachable}.", file=sys.stderr)
        return 1
    print(report(results, several))
    return 0


if __name__ == "__main__":
    sys.exit(main())
