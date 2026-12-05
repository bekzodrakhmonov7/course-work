"""The quotes suite (spec "Quotes suite", "Not-found path"): every answer of an ask run rated by the quotes it showed,
against the expected quotes of its question, with no person reading it.

An answerable question is correct when every key element is covered by a shown quote that is one of its expected
quotes, partially correct when some are, incorrect when none are or it ended "not found", failed or was stopped (or
was refused, failed to be asked, or has no record). A quote of a removed sentence counts like any shown quote; extra
quotes never lower a rating. A question not covered is right only if it ended "not found"; one answered with quotes is
listed with them. A shown quote matches an expected one when both are equal once their spaces are normalised.

Where an uncovered key element was lost: `not_in_found` when none of its expected quotes is a sentence of the found
passages' stored texts (passages.json, written by `passages` right after the run), `not_shown` otherwise.

It reads only the ask run folder and the question file, so it is re-run on a stored folder once the expected quotes
are corrected. A run holding an answer replayed from answer memory is refused, as is a question file whose asked
questions have no expected quotes or an unresolved `needs_attention`.

    uv run python -m evaluation.harness quotes --run E1-quotes --asked <ask run folder> [--questions <file>]

Written into its own run folder: run.toml, decisions.json (the counts, reported) and quotes.jsonl, one line per
question and repetition:

    id, repetition, hub, covered, outcome ("answered", "not_found", "failed", "stopped", "refused", "error",
    "record_missing"), not_found_path ("relevance_limit", "no_quote_shown" or null), rating ("correct",
    "partially_correct", "incorrect"; "right"/"wrong" for a question not covered), elements (per key element:
    element, covered_by {number, text} or null, lost_in "not_in_found"/"not_shown"/null), shown (the shown quotes,
    {number, text}), noise (shown quotes not expected), removed {number, checking, unchecked}, search_ms,
    first_words_ms, total_ms, from_memory, passages_not_read
"""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from functools import partial
from pathlib import Path

from course_work.services.rag.sentences import sentences
from evaluation.harness.suites import SuiteRefused, read_asked, run_suite

# The not-found path by the record's reason (course_work.models.NotFoundReason).
NOT_FOUND_PATHS = {"unrelated": "relevance_limit", "unanswered": "no_quote_shown"}
REMOVAL_REASONS = ("number", "checking", "unchecked")
RATINGS = ("correct", "partially_correct", "incorrect")


def _normal(text: str) -> str:
    return " ".join(text.split())


def _outcome(line: dict) -> str:
    if line.get("outcome") != "answered":
        return line.get("outcome") or "error"
    if not line.get("end"):
        return "record_missing"
    # "unsupported" is answered whole, as the asker sees it.
    return "answered" if line["end"] == "unsupported" else line["end"]


def _found_sentences(line: dict, texts: dict) -> tuple[set[str] | None, list[str]]:
    """The sentences of the answer's found passages, normalised, and the ids of those not read; None without a
    record."""
    if not line.get("end"):
        return None, []
    read = texts.get(f"{line['id']}#{line['repetition']}", {})
    ids = [p["passage_id"] for p in line.get("found") or []]
    found = {_normal(s) for i in ids if i in read for s in sentences(read[i])}
    return found, [i for i in ids if i not in read]


def _lost_in(expected: list[str], found: set[str] | None, not_read: list[str]) -> str | None:
    """The stage an uncovered element was lost in; None when it cannot be told (no record, a passage not read)."""
    if found is None:
        return None
    if any(_normal(q) in found for q in expected):
        return "not_shown"
    return None if not_read else "not_in_found"


def decide(line: dict, question: dict, texts: dict) -> dict:
    """The decision of one answer of `question`."""
    outcome = _outcome(line)
    shown = [{"number": q["number"], "text": q["content"]} for q in line.get("references") or []]
    removed = Counter(r["reason"] for r in line.get("removed") or [])
    row = {
        "id": line["id"],
        "repetition": line["repetition"],
        "hub": line["hub"],
        "covered": question["covered"],
        "outcome": outcome,
        "not_found_path": NOT_FOUND_PATHS.get(line.get("reason")) if outcome == "not_found" else None,
        "shown": shown,
        "removed": {reason: removed[reason] for reason in REMOVAL_REASONS},
        **{field: line.get(field) for field in ("search_ms", "first_words_ms", "total_ms")},
        "from_memory": bool(line.get("replayed") or line.get("from_memory")),
    }
    if not question["covered"]:
        return {**row, "rating": "right" if outcome == "not_found" else "wrong"}

    found, not_read = _found_sentences(line, texts)
    counted = outcome == "answered"
    by_text = {_normal(q["text"]): q for q in shown} if counted else {}
    elements = []
    for element, expected in enumerate(question["expected_quotes"]):
        covering = next((by_text[_normal(q)] for q in expected if _normal(q) in by_text), None)
        elements.append(
            {"element": element, "covered_by": covering, "lost_in": None if covering else _lost_in(expected, found, not_read)}
        )
    every_expected = {_normal(q) for expected in question["expected_quotes"] for q in expected}
    covered = sum(e["covered_by"] is not None for e in elements)
    rating = "correct" if covered == len(elements) else "partially_correct" if covered else "incorrect"
    return {
        **row,
        "rating": rating,
        "elements": elements,
        "noise": sum(_normal(q["text"]) not in every_expected for q in shown),
        "passages_not_read": not_read,
    }


def _refusals(lines: list[dict], questions: dict[str, dict]) -> list[str]:
    problems = []
    for line in lines:
        if line.get("replayed") or line.get("from_memory"):
            problems.append(f"{line['id']} #{line['repetition']} was replayed from answer memory")
    for id in sorted({line["id"] for line in lines}):
        question = questions.get(id)
        if question is None:
            problems.append(f"{id} is no question of the question file")
        elif question["covered"]:
            if "expected_quotes" not in question:
                problems.append(f"{id} has no expected quotes")
            elif question.get("needs_attention"):
                problems.append(f"{id} has an unresolved needs_attention")
    return problems


def quotes_suite(asked: Path, *, questions_path: Path | None = None) -> tuple[dict, list[dict], dict[str, object]]:
    """Rates every answer of the ask run `asked` against the expected quotes of its question file (the run's own
    unless `questions_path`). Returns the conditions, the decisions and the evidence (quotes.jsonl)."""
    description, lines = read_asked(asked)
    path = Path(questions_path or description["questions"])
    questions = {q["id"]: q for q in tomllib.loads(path.read_text(encoding="utf-8"))["questions"]}
    if problems := _refusals(lines, questions):
        raise SuiteRefused("; ".join(problems))
    passages = Path(asked) / "passages.json"
    read = json.loads(passages.read_text(encoding="utf-8")) if passages.exists() else {"texts": {}}
    if not passages.exists() and any(line.get("found") and questions[line["id"]]["covered"] for line in lines):
        raise SuiteRefused(f"{asked} holds no passages.json: run `passages` on it first")
    rows = [decide(line, questions[line["id"]], read["texts"]) for line in lines]

    first = [r for r in rows if r["repetition"] == 1]
    answerable = [r for r in first if r["covered"]]
    uncovered = [r for r in first if not r["covered"]]
    ratings = Counter(r["rating"] for r in answerable)
    paths = Counter(r["not_found_path"] for r in uncovered if r["rating"] == "right")
    decisions = [
        {
            "criterion": "answerable questions rated by their shown quotes (first repetition)",
            "passed": None,
            "questions": len(answerable),
            **{rating: ratings[rating] for rating in RATINGS},
        },
        {
            "criterion": "questions not covered ended not found (first repetition)",
            "passed": None,
            "questions": len(uncovered),
            "right": sum(r["rating"] == "right" for r in uncovered),
            "paths": {p: paths[p] for p in NOT_FOUND_PATHS.values()},
            "answered_with_quotes": [
                {"id": r["id"], "repetition": r["repetition"], "shown": r["shown"]}
                for r in rows
                if not r["covered"] and r["shown"]
            ],
        },
    ]
    conditions = {
        "asked": str(Path(asked).resolve()),
        "questions": str(path.resolve()),
        "model": description.get("model"),
        "load": description.get("load"),
        "passages_read_at": read.get("read_at"),
    }
    return conditions, decisions, {"quotes.jsonl": rows}


def add_command(commands, *, evaluation: Path, commit, run_folder) -> None:
    """The `quotes` command; `commit` and `run_folder` are the harness's."""
    made = commands.add_parser("quotes", help="rate every answer of an ask run by its shown quotes")
    made.add_argument("--run", required=True, help="the suite run's name; names its run folder")
    made.add_argument("--asked", required=True, help="the run folder of the ask command, its passages read")
    made.add_argument("--questions", help="the question file (default: the ask run's own)")
    made.add_argument("--runs", default=str(evaluation / "runs"), help="where run folders are made")
    made.set_defaults(command_function=partial(run_suite, _quotes, commit=commit, make_folder=run_folder))


def _quotes(args):
    return quotes_suite(Path(args.asked), questions_path=args.questions and Path(args.questions))
