"""The measures of a run folder of `ask` (ticket 06), from its answers.jsonl: source hit rate and the "not found" share
of the first run, and the times of runs 2 and 3; each for all questions and for the Lithuanian ones apart. Each gives
its rows, one per answer (written as CSV), and its summary (JSON): value, n, the exclusions counted, the criterion of
Table 12 and the verdict.

Which answers (the author, 25 November 2026; B6, point 2; Table 12): correctness, faithfulness, source hit rate and
the "not found" share come from the first run of each model; the times from runs 2 and 3. A command never stops on an
answer without a question record: it counts as the author's second answers say."""

from __future__ import annotations

import math
import tomllib
from datetime import datetime
from pathlib import Path

# The subsets every measure is given for: all questions, and those asked in Lithuanian.
SUBSETS = {"all": lambda question: True, "lt": lambda question: question["language"] == "lt"}
FIRST_RUN = 1
TIMED_RUNS = (2, 3)
# Table 12.
SOURCE_HIT_CRITERION = 0.90
NOT_FOUND_CRITERION = 0.90
TIME_SHARE_CRITERION = 0.90
FIRST_WORDS_LIMIT_MS = 4_000
TOTAL_LIMIT_MS = 20_000
PERCENTILES = (50, 90, 95)
TIME_FIELDS = ("search_ms", "first_words_ms", "total_ms")
# The ends of a question record whose answer has no time that counts: it did not come whole.
UNTIMED_ENDS = ("failed", "stopped")
# Why a sentence of the answering model was removed, as its question record says.
REMOVAL_REASONS = ("number", "checking", "unchecked")


def read_time(text: str) -> datetime:
    """A time as the API and the run folders write it (ISO 8601, "Z" for UTC)."""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def read_questions(path: Path) -> dict[str, dict]:
    """questions.toml by question id."""
    return {q["id"]: q for q in tomllib.loads(Path(path).read_text(encoding="utf-8"))["questions"]}


def first_run(answers: list[dict]) -> list[dict]:
    """The answers of the first run."""
    return [a for a in answers if a["repetition"] == FIRST_RUN]


def record_state(answer: dict) -> str:
    """Whether the answer has its question record: "kept", "record missing" (accepted, not in the export), or the
    outcome of a question the wiki did not accept ("refused", "error")."""
    if answer.get("end"):
        return "kept"
    if answer.get("record_missing"):
        return "record missing"
    return answer.get("outcome") or "error"


def end_shown(answer: dict) -> str:
    """The recorded end as the sheets and lists show it: "not found" for not_found; "record missing" or the outcome
    when there is no record."""
    if answer.get("end"):
        return answer["end"].replace("_", " ")
    return record_state(answer)


def verdict(value: float | None, criterion: float) -> str:
    if value is None:
        return "no answers"
    return "met" if value >= criterion else "not met"


def share(part: int, of: int) -> float | None:
    return part / of if of else None


# Source hit rate --------------------------------------------------------------------------------------------------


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


def source_hit_rate(answers: list[dict], questions: dict[str, dict], items: dict[str, dict]) -> tuple[list, dict]:
    """Of the first run's answers to answerable questions, the share whose expected source was among the passages
    given to the model. An answer without a record is a miss, listed."""
    rows = [
        {
            "id": a["id"],
            "language": questions[a["id"]]["language"],
            "expected_source": questions[a["id"]]["source"],
            "record": record_state(a),
            "hit": source_hit(a, questions[a["id"]]["source"], items),
        }
        for a in first_run(answers)
        if questions[a["id"]]["covered"]
    ]
    summary = {}
    for subset, belongs in SUBSETS.items():
        of = [r for r in rows if belongs(questions[r["id"]])]
        value = share(sum(r["hit"] for r in of), len(of))
        summary[subset] = {
            "value": value,
            "n": len(of),
            "hits": sum(r["hit"] for r in of),
            "misses": [r["id"] for r in of if not r["hit"]],
            "exclusions": {
                "record_missing_counted_as_miss": sum(r["record"] == "record missing" for r in of),
                "refused_counted_as_miss": sum(r["record"] == "refused" for r in of),
            },
            "criterion": f">= {SOURCE_HIT_CRITERION:.2f}",
            "verdict": verdict(value, SOURCE_HIT_CRITERION),
        }
    return rows, summary


# "Not found" ------------------------------------------------------------------------------------------------------


def not_found_share(answers: list[dict], questions: dict[str, dict]) -> tuple[list, dict]:
    """Of the first run's answers to questions not covered, the share that ended "not found"; the others listed with
    the first line of their answer (B6, Part 2, point 9). An answer without a record did not end "not found"."""
    rows = [
        {
            "id": a["id"],
            "language": questions[a["id"]]["language"],
            "end": end_shown(a),
            "not_found": a.get("end") == "not_found",
            "first_line": _first_line(a.get("answer")),
        }
        for a in first_run(answers)
        if not questions[a["id"]]["covered"]
    ]
    summary = {}
    for subset, belongs in SUBSETS.items():
        of = [r for r in rows if belongs(questions[r["id"]])]
        value = share(sum(r["not_found"] for r in of), len(of))
        summary[subset] = {
            "value": value,
            "n": len(of),
            "not_found": sum(r["not_found"] for r in of),
            "others": [{"id": r["id"], "end": r["end"], "first_line": r["first_line"]} for r in of if not r["not_found"]],
            "exclusions": {"without_record_counted_as_other": sum(r["end"] in ("record missing", "refused", "error")
                                                                  for r in of)},
            "criterion": f">= {NOT_FOUND_CRITERION:.2f}",
            "verdict": verdict(value, NOT_FOUND_CRITERION),
        }
    return rows, summary


def _first_line(text: str | None) -> str:
    return next(iter((text or "").strip().splitlines()), "")


# Removed sentences ------------------------------------------------------------------------------------------------


def removed_sentences(answers: list[dict], questions: dict[str, dict]) -> tuple[list, dict]:
    """Of the first run's answers, how many of the answering model's sentences each had removed, by reason (its
    question record's `removed`): `number` (the number rule), `checking` (the checking model), `unchecked` (the
    checking model could not be reached). Reported, with no criterion: what the checks took from the asker's sight."""
    rows = []
    for a in first_run(answers):
        reasons = [removed["reason"] for removed in a.get("removed") or []]
        rows.append(
            {
                "id": a["id"],
                "language": questions[a["id"]]["language"],
                "record": record_state(a),
                **{reason: reasons.count(reason) for reason in REMOVAL_REASONS},
            }
        )
    summary = {}
    for subset, belongs in SUBSETS.items():
        of = [r for r in rows if belongs(questions[r["id"]])]
        summary[subset] = {
            "n": len(of),
            "removed": {reason: sum(r[reason] for r in of) for reason in REMOVAL_REASONS},
            "answers_with_a_removed_sentence": sum(any(r[reason] for reason in REMOVAL_REASONS) for r in of),
        }
    return rows, summary


# Times ------------------------------------------------------------------------------------------------------------


def nearest_rank(values: list[float | None], percentile: int) -> float | None:
    """The `percentile`th percentile by nearest rank, no interpolation: the value at rank ceil(p/100 * n). A missing
    value (None) lies above every value; None when the rank falls on one."""
    ordered = sorted(values, key=lambda v: math.inf if v is None else v)
    if not ordered:
        return None
    return ordered[max(1, math.ceil(percentile / 100 * len(ordered))) - 1]


def without_time(answer: dict) -> str | None:
    """Why the answer has no time that counts, or None: refused, error, record_missing, failed, stopped."""
    state = record_state(answer)
    if state == "record missing":
        return "record_missing"
    if state != "kept":
        return state
    if answer["end"] in UNTIMED_ENDS:
        return answer["end"]
    return None


def times(answers: list[dict], questions: dict[str, dict]) -> tuple[list, dict]:
    """Of runs 2 and 3: the share of answers whose first words came within 4 s and whose whole answer within 20 s
    (Table 12, over the answerable questions; the questions not covered apart, descriptive), and the percentiles of
    the three times by nearest rank. An answer without a time misses both thresholds and lies above every value; it is
    counted, never left out."""
    rows = []
    for a in answers:
        if a["repetition"] not in TIMED_RUNS:
            continue
        reason = without_time(a)
        rows.append(
            {
                "id": a["id"],
                "repetition": a["repetition"],
                "covered": questions[a["id"]]["covered"],
                "language": questions[a["id"]]["language"],
                "end": end_shown(a),
                "without_time": reason or "",
                **{field: None if reason else a.get(field) for field in TIME_FIELDS},
            }
        )
    summary = {}
    for population, covered in (("answerable", True), ("not_covered", False)):
        summary[population] = {}
        for subset, belongs in SUBSETS.items():
            of = [r for r in rows if r["covered"] == covered and belongs(questions[r["id"]])]
            summary[population][subset] = _times_summary(of, judged=covered)
    return rows, summary


def _times_summary(rows: list[dict], *, judged: bool) -> dict:
    def within(field: str, limit: int) -> dict:
        value = share(sum(r[field] is not None and r[field] <= limit for r in rows), len(rows))
        found = {"value": value, "n": len(rows), "limit_ms": limit}
        if judged:
            found |= {"criterion": f">= {TIME_SHARE_CRITERION:.2f}", "verdict": verdict(value, TIME_SHARE_CRITERION)}
        return found

    reasons = ("error", "failed", "stopped", "record_missing", "refused")
    return {
        "n": len(rows),
        "first_words_within_4_s": within("first_words_ms", FIRST_WORDS_LIMIT_MS),
        "total_within_20_s": within("total_ms", TOTAL_LIMIT_MS),
        "percentiles": {
            field: {f"p{p}": nearest_rank([r[field] for r in rows], p) for p in PERCENTILES} for field in TIME_FIELDS
        },
        "without_time": {reason: sum(r["without_time"] == reason for r in rows) for reason in reasons},
        "refused": [{"id": r["id"], "repetition": r["repetition"]} for r in rows if r["without_time"] == "refused"],
    }
