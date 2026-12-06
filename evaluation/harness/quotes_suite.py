"""The quotes suite (spec "Quotes suite", "Not-found path"): every answer of an ask run rated by the quotes it showed,
against the expected quotes of its question, with no person reading it.

An answerable question is correct when every key element is covered by a shown quote that is one of its expected
quotes, partially correct when some are, incorrect when none are or it ended "not found", failed or was stopped (or
was refused, failed to be asked, or has no record). A quote of a removed sentence counts like any shown quote; extra
quotes never lower a rating. A question not covered is right only if it ended "not found"; one answered with quotes is
listed with them. A shown quote matches an expected one when both are equal once their spaces are normalised.

Where an uncovered key element was lost, by the answer's rebuilt sentences given (sentences_given.json, written by
`sentences-given`, sentences_given.py) when it matches the record: `not_in_found` when none of its expected quotes is
a sentence of the passages found, `not_given` when none is among the sentences the answering model was given (none
were when it was not asked), `not_shown` otherwise. Without a matching rebuild the record alone is read, with the
found passages' stored texts (passages.json, written by `passages` right after the run): once the answering model was
asked the record keeps only the passages that gave a sentence, so the middle stage is unknown and the suite says
`not_in_found_or_not_given` or `not_given_or_not_shown`; when it was not asked the record keeps every passage found
and nothing was given, so `not_in_found` or `not_given`. A rebuild that differs from its record is not used, and
listed with its mismatches.

It reads only the ask run folder and the question file, so it is re-run on a stored folder once the expected quotes
are corrected. A run holding an answer replayed from answer memory is refused, as is a question file whose asked
questions have no expected quotes or an unresolved `needs_attention`.

    uv run python -m evaluation.harness quotes --run E1-quotes --asked <ask run folder> [--questions <file>]

Written into its own run folder: run.toml, decisions.json (the counts, reported) and quotes.jsonl, one line per
question and repetition:

    id, repetition, hub, covered, outcome ("answered", "not_found", "failed", "stopped", "refused", "error",
    "record_missing"), not_found_path ("relevance_limit", "no_quote_shown" or null), rating ("correct",
    "partially_correct", "incorrect"; "right"/"wrong" for a question not covered), elements (per key element:
    element, covered_by {number, text} or null, lost_in "not_in_found"/"not_given"/"not_shown", one of the two pairs
    above, or null), shown (the shown quotes, {number, text}), noise (shown quotes not expected), removed {number,
    checking, unchecked}, search_ms, first_words_ms, total_ms, from_memory, passages_not_read, sentences_given
    ("rebuilt", "mismatched" or null), rebuild_mismatches
"""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from functools import partial
from pathlib import Path

from course_work.services.rag.sentences import sentences
from evaluation.harness.sentences_given import FILE as SENTENCES_GIVEN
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


def _key(line: dict) -> str:
    return f"{line['id']}#{line['repetition']}"


def _usable(rebuilt: dict, line: dict) -> dict | None:
    """The answer's rebuilt sentences given, unless it has none or it differs from the record."""
    rebuild = rebuilt.get(_key(line))
    return rebuild if rebuild is not None and not rebuild["mismatches"] else None


class _Stages:
    """What is known of an answer's passages found and sentences given: from its rebuild when it matches the record;
    otherwise from the record alone, whose `found` keeps every passage found only when no answering model was asked
    (and then nothing was given), and once it was asked only the passages that gave a sentence."""

    def __init__(self, line: dict, texts: dict, rebuild: dict | None):
        self.recorded = bool(line.get("end"))
        self.rebuilt = rebuild is not None
        self.asked = line.get("model") is not None
        if rebuild is not None:
            passages, self.not_read = [p["text"] for p in rebuild["found"]], []
            self.given = {_normal(g["text"]) for g in rebuild["given"]}
        else:
            read = texts.get(_key(line), {})
            ids = [p["passage_id"] for p in line.get("found") or []]
            passages, self.not_read = [read[i] for i in ids if i in read], [i for i in ids if i not in read]
            self.given = None if self.asked else set()
        self.found = {_normal(s) for passage in passages for s in sentences(passage)}

    def lost_in(self, expected: list[str]) -> str | None:
        """The stage an uncovered element was lost in; a pair of stages when the record cannot tell which (no rebuild);
        None when nothing can be told (no record, a passage not read)."""
        if not self.recorded:
            return None
        if not any(_normal(q) in self.found for q in expected):
            if self.not_read:
                return None
            return "not_in_found_or_not_given" if self.given is None else "not_in_found"
        if self.given is None:
            return "not_given_or_not_shown"
        return "not_shown" if any(_normal(q) in self.given for q in expected) else "not_given"


def decide(line: dict, question: dict, texts: dict, rebuilt: dict) -> dict:
    """The decision of one answer of `question`."""
    outcome = _outcome(line)
    rebuild = rebuilt.get(_key(line))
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
        "sentences_given": None if rebuild is None else "mismatched" if rebuild["mismatches"] else "rebuilt",
        "rebuild_mismatches": rebuild["mismatches"] if rebuild else [],
    }
    if not question["covered"]:
        return {**row, "rating": "right" if outcome == "not_found" else "wrong"}

    stages = _Stages(line, texts, _usable(rebuilt, line))
    counted = outcome == "answered"
    by_text = {_normal(q["text"]): q for q in shown} if counted else {}
    elements = []
    for element, expected in enumerate(question["expected_quotes"]):
        covering = next((by_text[_normal(q)] for q in expected if _normal(q) in by_text), None)
        elements.append(
            {"element": element, "covered_by": covering, "lost_in": None if covering else stages.lost_in(expected)}
        )
    every_expected = {_normal(q) for expected in question["expected_quotes"] for q in expected}
    covered = sum(e["covered_by"] is not None for e in elements)
    rating = "correct" if covered == len(elements) else "partially_correct" if covered else "incorrect"
    return {
        **row,
        "rating": rating,
        "elements": elements,
        "noise": sum(_normal(q["text"]) not in every_expected for q in shown),
        "passages_not_read": stages.not_read,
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
    given_path = Path(asked) / SENTENCES_GIVEN
    given = json.loads(given_path.read_text(encoding="utf-8")) if given_path.exists() else None
    rebuilt = given["answers"] if given else {}
    passages = Path(asked) / "passages.json"
    read = json.loads(passages.read_text(encoding="utf-8")) if passages.exists() else {"texts": {}}
    if not passages.exists() and any(
        line.get("found") and questions[line["id"]]["covered"] and not _usable(rebuilt, line) for line in lines
    ):
        raise SuiteRefused(f"{asked} holds no passages.json: run `passages` on it first")
    rows = [decide(line, questions[line["id"]], read["texts"], rebuilt) for line in lines]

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
        {
            "criterion": "sentences given rebuilt and matching the record (every repetition)",
            "passed": None,
            "answers": len(rows),
            "rebuilt": sum(r["sentences_given"] == "rebuilt" for r in rows),
            "mismatched": [
                {"id": r["id"], "repetition": r["repetition"], "mismatches": r["rebuild_mismatches"]}
                for r in rows
                if r["sentences_given"] == "mismatched"
            ],
            "failed": given["errors"] if given else {},
        },
    ]
    conditions = {
        "asked": str(Path(asked).resolve()),
        "questions": str(path.resolve()),
        "model": description.get("model"),
        "load": description.get("load"),
        "passages_read_at": read.get("read_at"),
        # None: no sentences_given.json, so the stage `not_given` is told apart from no other.
        "sentences_given_rebuilt_at": given and given["rebuilt_at"],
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
