"""The measures of a run folder of `ask` (ticket 06), from its answers.jsonl: source hit rate and the "not found" share
of the first run, and the answers timed (runs 2 and 3); each for all questions and for the Lithuanian ones apart.

Which answers (the author, 25 November 2026; B6, point 2; Table 12): correctness, faithfulness, source hit rate and
the "not found" share come from the first run of each model; the times from runs 2 and 3."""

from __future__ import annotations

import tomllib
from pathlib import Path

# The subsets every measure is given for: all questions, and those asked in Lithuanian.
SUBSETS = {"all": lambda question: True, "lt": lambda question: question["language"] == "lt"}
FIRST_RUN = 1
TIMED_RUNS = (2, 3)


class UndecidedAnswers(ValueError):
    """Answers of the first run that have no end of a question record (refused, failed before the wiki accepted them,
    or their record missing): how they count is not decided yet."""


def read_questions(path: Path) -> dict[str, dict]:
    """questions.toml by question id."""
    return {q["id"]: q for q in tomllib.loads(Path(path).read_text(encoding="utf-8"))["questions"]}


def first_run(answers: list[dict]) -> list[dict]:
    """The answers of the first run; refused when any of them has no record end."""
    found = [a for a in answers if a["repetition"] == FIRST_RUN]
    if undecided := [a["id"] for a in found if not a.get("end")]:
        raise UndecidedAnswers(f"first-run answers without a record end: {', '.join(undecided)}")
    return found


def timed_answers(answers: list[dict]) -> list[dict]:
    """The answers whose times are measured: runs 2 and 3."""
    return [a for a in answers if a["repetition"] in TIMED_RUNS]


def source_hit(answer: dict, expected: str, items: dict[str, dict]) -> bool:
    """Whether a passage given to the model (the question record's `found`) came from a version of the expected source,
    an item id of the fixture; `items` are those of the load's identifiers.json."""
    versions = set(items[expected]["versions"].values())
    return any(
        version in versions
        for passage in answer.get("found") or []
        for version in (passage.get("page_version_id"), passage.get("attachment_version_id"))
        if version
    )


def source_hit_rate(answers: list[dict], questions: dict[str, dict], items: dict[str, dict]) -> dict:
    """Of the first run's answers to answerable questions, the share whose expected source was among the passages
    given to the model, with the misses by question id; per subset."""
    asked = [a for a in first_run(answers) if questions[a["id"]]["covered"]]
    rates = {}
    for subset, belongs in SUBSETS.items():
        of = [a for a in asked if belongs(questions[a["id"]])]
        hits = [a for a in of if source_hit(a, questions[a["id"]]["source"], items)]
        rates[subset] = {
            "hits": len(hits),
            "of": len(of),
            "share": len(hits) / len(of) if of else None,
            "misses": [a["id"] for a in of if a not in hits],
        }
    return rates


def not_found_share(answers: list[dict], questions: dict[str, dict]) -> dict:
    """Of the first run's answers to questions not covered, the share that ended "not found"; the others listed with
    the first line of their answer (B6, Part 2, point 9); per subset."""
    asked = [a for a in first_run(answers) if not questions[a["id"]]["covered"]]
    shares = {}
    for subset, belongs in SUBSETS.items():
        of = [a for a in asked if belongs(questions[a["id"]])]
        not_found = [a for a in of if a["end"] == "not_found"]
        shares[subset] = {
            "not_found": len(not_found),
            "of": len(of),
            "share": len(not_found) / len(of) if of else None,
            "others": [
                {"id": a["id"], "end": a["end"], "first_line": _first_line(a.get("answer"))}
                for a in of
                if a["end"] != "not_found"
            ],
        }
    return shares


def _first_line(text: str | None) -> str:
    return next(iter((text or "").strip().splitlines()), "")
