"""The rating rule of answer correctness (evaluation/rating_rule.md): the rating that follows from a rater's marks
(Part 1, Step 3), and the agreement of two raters on the same answers (Part 2, point 8)."""

from __future__ import annotations

import random
import tomllib
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

RATINGS = ("correct", "partially correct", "incorrect")
MARKS = ("R", "M", "W")
# The recorded ends an answer is incorrect by, whatever its marks (Step 3).
INCORRECT_ENDS = ("not_found", "failed", "stopped")
# The second rater's sample (Part 2, step 1): 20 of the 40 answerable questions, by the language of the question.
SAMPLE_BY_LANGUAGE = {"lt": 4, "en": 16}


def second_rater_sample(questions: Path, *, seed: int) -> list[str]:
    """The ids of the questions the second rater rates: of the answerable questions of the file, 4 of those in
    Lithuanian and 16 of those in English, drawn with `seed`, in the file's order."""
    answerable = [q for q in tomllib.loads(Path(questions).read_text(encoding="utf-8"))["questions"] if q["covered"]]
    draw = random.Random(seed)
    chosen = set()
    for language, how_many in SAMPLE_BY_LANGUAGE.items():
        chosen |= set(draw.sample(sorted(q["id"] for q in answerable if q["language"] == language), how_many))
    return [q["id"] for q in answerable if q["id"] in chosen]


def rating(marks: list[str], *, contradiction: bool, end: str) -> str:
    """The rating of an answer from the marks of its key elements (R, M, W), its mark C, and the recorded end of its
    question record. "unsupported" is rated like any other end."""
    marks = [mark.strip().upper() for mark in marks]
    if wrong := [mark for mark in marks if mark not in MARKS]:
        raise ValueError(f"a key element is marked R, M or W, not {wrong}")
    if end in INCORRECT_ENDS or "W" in marks or "R" not in marks:
        return "incorrect"
    if all(mark == "R" for mark in marks) and not contradiction:
        return "correct"
    return "partially correct"


def agreement(pairs: Iterable[tuple[str, str]]) -> dict:
    """Of the pairs (rater A's rating, rater B's rating) of the same answers: their number, the share of identical
    ratings, Cohen's (1960) kappa (None when it is undefined: both raters gave one and the same rating only), and the
    3 x 3 table, rater A's rating -> rater B's rating -> how many."""
    pairs = list(pairs)
    table = {a: {b: 0 for b in RATINGS} for a in RATINGS}
    for a, b in pairs:
        table[a][b] += 1
    n = len(pairs)
    observed = sum(table[r][r] for r in RATINGS) / n
    of_a, of_b = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(of_a[r] * of_b[r] for r in RATINGS) / n**2
    kappa = None if expected == 1 else (observed - expected) / (1 - expected)
    return {"pairs": n, "identical_share": observed, "kappa": kappa, "table": table}
