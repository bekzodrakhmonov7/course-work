"""The quotes suite (spec "Quotes suite", "Not-found path"): every answer of an ask run rated by the quotes it showed,
against the expected quotes of its question, with no person reading it.

An answerable question is correct when every key element is covered by a shown quote that is one of its expected
quotes, partially correct when some are, incorrect when none are or it ended "not found", failed or was stopped (or
was refused, failed to be asked, or has no record). It has any number of key elements, and a shown quote covers an
element whichever of the question's pages and attachments it is a sentence of. A quote of a removed sentence counts
like any shown quote; extra quotes never lower a rating. A question not covered is right only if it ended "not
found"; one answered with quotes is listed with them. A shown quote matches an expected one when both are equal once
their spaces are normalised.

The second figure (the spec of the complex questions, "Stage 1: the evaluation", Rating): each key element says
whether a verified sentence names a quote that covers it. An element covered only by the quotes of removed sentences,
or of an answer shown unchecked, is covered for the rating and in no verified sentence.

Where an uncovered key element was lost, by the answer's rebuilt sentences given (sentences_given.json, written by
`sentences-given`, sentences_given.py) when it matches the record: `not_in_found` when none of its expected quotes is
a sentence of the passages found, `not_given` when none is among the sentences the answering model was given (none
were when it was not asked), `not_shown` otherwise. A sentence given as a neighbour of a chosen one is given like any
other; one of the passages found that is neither chosen nor a neighbour, or that the cut of the prompt's limit
dropped, a chosen sentence or its neighbour, was not given. Without a matching rebuild the record alone is read, with
the found passages' stored texts (passages.json, written by `passages` right after the run): once the answering model
was asked the record keeps only the passages that gave a sentence, so the middle stage is unknown and the suite says
`not_in_found_or_not_given` or `not_given_or_not_shown`; when it was not asked the record keeps every passage found
and nothing was given, so `not_in_found` or `not_given`. A rebuild that differs from its record is not used, and
listed with its mismatches. A fourth stage is told of a covered element: `sentence_removed` when its expected quote
was shown while every sentence naming it was removed, with why, by the removed sentences the question record keeps:
the number rule, the checking model, or unchecked. It is no loss for the rating and a loss for the second figure.

A guarding question is rated by the rule of its guarding kind: one covered in part by the key elements of the part
the documentation covers, as any answerable question; a follow-up question not answered as any question not covered;
one asking for a calculation by the key elements of the documentation's facts, and incorrect whatever it covers once
a verified sentence shows one of the values its question lists as forbidden (`forbidden_values`), written as there,
whatever the case and the spaces. Letters may follow the value, so a number word listed as its stem is shown with
every case ending and a number with its unit written onto it, and so may zero cents ("250" in "EUR 250.00"); it is
not shown as the end of a longer word or as a part of another number ("250" in "1250", "0.250", "2507", "250.5" or
"250,000"). A value in a removed sentence alone, whose text the asker does not see, does not count.

A question whose kept answer failed because the reranking model did not answer (the answer's `failure`, asking.py)
has the outcome "reranking_model_failed" and no rating: it is no wrong answer, and the run is one to repeat. A
question left out, as a question before it in its chat session failed twice, was never asked: it gets no decision.

It reads only the ask run folder and the question file, so it is re-run on a stored folder once the expected quotes
are corrected. A run holding an answer replayed from answer memory is refused, as is a question file whose asked
questions have no expected quotes or an unresolved `needs_attention`, or name an unknown guarding kind.

    uv run python -m evaluation.harness quotes --run E1-quotes --asked <ask run folder> [--questions <file>]

Written into its own run folder: run.toml, decisions.json and quotes.jsonl.

decisions.json, every count over every repetition: the answerable questions by rating and the questions not covered
that ended "not found", neither with the guarding questions (`questions`, how many questions, and `answers`, how many
decisions of them); the guarding questions by guarding kind (`kinds`), with the forbidden values shown; the rebuilds
that match their record; that no question failed because the reranking model did not answer, with those that did
(`failed`, each with its chat session and place) and `repeat`, whether the run is one to repeat; the questions left
out (`left_out`, each with its chat session, place, repetition and the question that failed). All are reported and
neither passed nor failed, but the one of the reranking model: a run to repeat fails it, so the command ends with 1,
its outputs written all the same.

quotes.jsonl, one line, a decision, per question asked and repetition:

    id, repetition, hub, category (null for a guarding question and in the frozen set), guarding_kind (null for a
    question that is no guarding question), session and place (the chat session of the question file and the place
    in it; null for a question that names neither, as every question of the frozen set), covered, outcome
    ("answered", "not_found", "failed", "stopped", "refused", "error", "record_missing",
    "reranking_model_failed"), not_found_path ("relevance_limit",
    "no_quote_shown" or null), rating ("correct", "partially_correct", "incorrect"; "right"/"wrong" for a question
    not covered; null for "reranking_model_failed", which has none of elements, noise, passages_not_read), elements
    (per key element: element, covered_by {number, text} or null, in_verified_sentence, lost_in
    "not_in_found"/"not_given"/"not_shown", one of the two pairs above, "sentence_removed" of a covered element, or
    null, sentence_removed_for (of "sentence_removed": the reasons among "number", "checking", "unchecked")), shown
    (the shown quotes, {number, text}), noise (shown quotes not expected), forbidden_values_shown (only of a question
    that lists forbidden values: {value, sentence}), removed {number, checking, unchecked}, search_ms,
    first_words_ms, total_ms, from_memory, passages_not_read, sentences_given ("rebuilt", "mismatched" or null),
    rebuild_mismatches
"""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from functools import partial
from pathlib import Path

from evaluation.harness.asking import RERANKING_MODEL_FAILED
from evaluation.harness.expected_quotes import current_sentences, normal
from evaluation.harness.measures import REMOVAL_REASONS
from evaluation.harness.passages import key_of
from evaluation.harness.sentences_given import FILE as SENTENCES_GIVEN
from evaluation.harness.suites import SuiteRefused, read_asked, run_suite
from evaluation.questions.check_questions import GUARDING_KINDS, expected_quote_problems

# The not-found path by the record's reason (course_work.models.NotFoundReason).
NOT_FOUND_PATHS = {"unrelated": "relevance_limit", "unanswered": "no_quote_shown"}
RATINGS = ("correct", "partially_correct", "incorrect")
# The ratings of a question not covered.
NOT_COVERED_RATINGS = ("right", "wrong")
# The guarding kind whose questions are not covered, and so rated right or wrong; those of the other two are
# answerable (check_questions.GUARDING_KINDS).
FOLLOW_UP_NOT_ANSWERED = "follow_up_not_answered"

# Where an uncovered key element was lost (`lost_in`), and what each value tells of the two stages before showing:
# whether the element was among the sentences of the passages found, and among the sentences given; None where the
# value leaves the stage open. The pairs come from the record alone (no matching rebuild, the answering model asked).
# A `lost_in` of null (no record, a passage not read) tells neither stage; a covered element was found and given.
LOST_IN = {
    "not_in_found": (False, False),
    "not_given": (True, False),
    "not_shown": (True, True),
    "not_in_found_or_not_given": (None, False),
    "not_given_or_not_shown": (True, None),
}
# The outcome of a question that failed because the reranking model did not answer, as the ask command tells it of
# its answer (`failure`, asking.py): it has no rating and counts in no share, and its run is one to repeat.
RERANKING_FAILURE = "reranking_model_failed"
# The outcome the ask command keeps of a question it never asked (asking.py).
LEFT_OUT = "left_out"
# The fourth stage, the `lost_in` of a key element that is covered: its expected quote was shown, while every sentence
# naming it was removed (`sentence_removed_for` gives why). No loss for the rating, as the quote still covers its
# element; a loss for the second figure, the key elements covered by a verified sentence.
SENTENCE_REMOVED = "sentence_removed"


def stages(element: dict) -> tuple[bool | None, bool | None]:
    """Whether a key element of a decision was in the passages found, and among the sentences given (None: unknown)."""
    if element["covered_by"] is not None:
        return True, True
    return LOST_IN.get(element["lost_in"], (None, None))


def _replayed(line: dict) -> bool:
    return bool(line.get("replayed") or line.get("from_memory"))


def _outcome(line: dict) -> str:
    if (line.get("failure") or {}).get("cause") == RERANKING_MODEL_FAILED:
        return RERANKING_FAILURE
    if line.get("outcome") != "answered":
        return line.get("outcome") or "error"
    if not line.get("end"):
        return "record_missing"
    # "unsupported" is answered whole, as the asker sees it.
    return "answered" if line["end"] == "unsupported" else line["end"]


def _usable(rebuilt: dict, line: dict) -> dict | None:
    """The answer's rebuilt sentences given, unless it has none or it differs from the record."""
    rebuild = rebuilt.get(key_of(line))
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
            self.given = {normal(g["text"]) for g in rebuild["given"]}
        else:
            read = texts.get(key_of(line), {})
            ids = [p["passage_id"] for p in line.get("found") or []]
            passages, self.not_read = [read[i] for i in ids if i in read], [i for i in ids if i not in read]
            self.given = None if self.asked else set()
        self.found = {normal(s) for s in current_sentences(passages)}

    def lost_in(self, expected: list[str]) -> str | None:
        """The stage an uncovered element was lost in; a pair of stages when the record cannot tell which (no rebuild);
        None when nothing can be told (no record, a passage not read)."""
        if not self.recorded:
            return None
        if not any(normal(q) in self.found for q in expected):
            if self.not_read:
                return None
            return "not_in_found_or_not_given" if self.given is None else "not_in_found"
        if self.given is None:
            return "not_given_or_not_shown"
        return "not_shown" if any(normal(q) in self.given for q in expected) else "not_given"


def _named_by_verified_sentences(line: dict, shown: list[dict]) -> set[str]:
    """The texts of the shown quotes that a verified sentence of the answer names. A verified sentence keeps every
    quote number it names, also of a quote shown before it, under a removed sentence or another verified one."""
    text_of = {quote["number"]: normal(quote["text"]) for quote in shown}
    return {
        text_of[number]
        for part in line.get("parts") or []
        if part["kind"] == "verified"
        for number in part.get("quote_numbers") or []
        if number in text_of
    }


def _removed_for(line: dict, shown: list[dict]) -> dict[str, set[str]]:
    """Why the sentences naming each shown quote were removed, by the quote's text: the reasons the question record
    keeps of its removed sentences (`removed`), a sentence left unchecked among them."""
    text_of = {quote["number"]: normal(quote["text"]) for quote in shown}
    reasons: dict[str, set[str]] = {}
    for sentence in line.get("removed") or []:
        for number in sentence.get("quote_numbers") or []:
            if number in text_of:
                reasons.setdefault(text_of[number], set()).add(sentence["reason"])
    return reasons


# What may not stand right before a forbidden value for a sentence to show it: a letter or a digit, or a digit and its
# decimal mark, as the value would then be the end of a longer word or of another number ("140" and "0.40" show no
# "40").
_NOT_THE_END_OF_ANOTHER = r"(?<!\w)(?<!\d[.,])"
# What may not stand right after it: a digit, or a decimal mark and digits other than one or two zeros, as the value
# would then begin another number ("405", "40.5" and "40,000" show no "40"). Letters may: a number word is listed as
# its stem, so that every case ending shows it ("dvidešimt ketur" in "dvidešimt keturis"), and a unit may be written
# onto a number ("40EUR"); so may zero cents ("40.00", "40,0").
_NOT_THE_START_OF_ANOTHER_NUMBER = r"(?!\d|[.,](?!0{1,2}(?!\d))\d)"


def _shows(sentence: str, value: str) -> bool:
    """Whether `sentence` shows `value`: its words as written, whatever their case and the spaces between them, with
    letters or zero cents after it or not, and not as the end of a longer word or as a part of another number."""
    words = r"\s+".join(re.escape(word) for word in value.split())
    pattern = f"{_NOT_THE_END_OF_ANOTHER}{words}{_NOT_THE_START_OF_ANOTHER_NUMBER}"
    return re.search(pattern, sentence, flags=re.IGNORECASE) is not None


def _forbidden_values_shown(line: dict, values: list[str]) -> list[dict]:
    """Each of the forbidden `values` a verified sentence of the answer shows, with that sentence. The text of a
    removed sentence is not shown to the asker, so a value in it alone is none of these."""
    return [
        {"value": value, "sentence": part["text"]}
        for part in line.get("parts") or []
        if part["kind"] == "verified"
        for value in values
        if _shows(part["text"], value)
    ]


def decide(line: dict, question: dict, texts: dict, rebuilt: dict) -> dict:
    """The decision of one answer of `question`."""
    outcome = _outcome(line)
    rebuild = rebuilt.get(key_of(line))
    shown = [{"number": q["number"], "text": q["content"]} for q in line.get("references") or []]
    removed = Counter(r["reason"] for r in line.get("removed") or [])
    guarding = question.get("guarding_kind")
    row = {
        "id": line["id"],
        "repetition": line["repetition"],
        "hub": line["hub"],
        # A guarding question has a guarding kind and belongs to no category.
        "category": None if guarding else question.get("category"),
        "guarding_kind": guarding,
        "session": line.get("session"),
        "place": line.get("place"),
        "covered": question["covered"],
        "outcome": outcome,
        "not_found_path": NOT_FOUND_PATHS.get(line.get("reason")) if outcome == "not_found" else None,
        "shown": shown,
        "removed": {reason: removed[reason] for reason in REMOVAL_REASONS},
        **{field: line.get(field) for field in ("search_ms", "first_words_ms", "total_ms")},
        "from_memory": _replayed(line),
        "sentences_given": None if rebuild is None else "mismatched" if rebuild["mismatches"] else "rebuilt",
        "rebuild_mismatches": rebuild["mismatches"] if rebuild else [],
    }
    if outcome == RERANKING_FAILURE:
        # No answer to rate, and no wrong answer: the run is repeated.
        return {**row, "rating": None}
    if not question["covered"]:
        return {**row, "rating": "right" if outcome == "not_found" else "wrong"}

    stages = _Stages(line, texts, _usable(rebuilt, line))
    counted = outcome == "answered"
    by_text = {normal(q["text"]): q for q in shown} if counted else {}
    named = _named_by_verified_sentences(line, shown) if counted else set()
    removed_for = _removed_for(line, shown) if counted else {}
    elements = []
    for element, expected in enumerate(question["expected_quotes"]):
        covering = next((by_text[normal(q)] for q in expected if normal(q) in by_text), None)
        in_verified_sentence = any(normal(q) in named for q in expected)
        # The fourth stage: shown, and every sentence naming it removed.
        sentence_removed = covering is not None and not in_verified_sentence
        reasons = {reason for q in expected for reason in removed_for.get(normal(q), ())} if sentence_removed else ()
        elements.append(
            {
                "element": element,
                "covered_by": covering,
                "in_verified_sentence": in_verified_sentence,
                "lost_in": SENTENCE_REMOVED if sentence_removed else None if covering else stages.lost_in(expected),
                "sentence_removed_for": [reason for reason in REMOVAL_REASONS if reason in reasons],
            }
        )
    every_expected = {normal(q) for expected in question["expected_quotes"] for q in expected}
    elements_covered = sum(e["covered_by"] is not None for e in elements)
    rating = (
        "correct" if elements_covered == len(elements) else "partially_correct" if elements_covered else "incorrect"
    )
    decided = {
        **row,
        "rating": rating,
        "elements": elements,
        "noise": sum(normal(q["text"]) not in every_expected for q in shown),
        "passages_not_read": stages.not_read,
    }
    if "forbidden_values" not in question:
        return decided
    # A question asking for a calculation: wrong, whatever it covers, once a verified sentence shows a derived value.
    forbidden = _forbidden_values_shown(line, question["forbidden_values"])
    return {**decided, "rating": "incorrect" if forbidden else rating, "forbidden_values_shown": forbidden}


def _refusals(lines: list[dict], questions: dict[str, dict]) -> list[str]:
    problems = []
    for line in lines:
        if _replayed(line):
            problems.append(f"{line['id']} #{line['repetition']} was replayed from answer memory")
    for id in sorted({line["id"] for line in lines}):
        question = questions.get(id)
        if question is None:
            problems.append(f"{id} is no question of the question file")
        elif question.get("guarding_kind") not in (None, *GUARDING_KINDS):
            # Decided all the same, it would be counted with no guarding kind and with no other question.
            problems.append(f"{id} names the unknown guarding kind {question['guarding_kind']!r}")
        elif question["covered"]:
            if "expected_quotes" not in question:
                problems.append(f"{id} has no expected quotes")
            elif shape := expected_quote_problems(question):
                problems += shape
            elif question.get("needs_attention"):
                problems.append(f"{id} has an unresolved needs_attention")
    return problems


def _counted(rows: list[dict], ratings: tuple[str, ...]) -> dict:
    """How many questions the decisions `rows` are of, how many answers they are, and how many of each of `ratings`."""
    of_each = Counter(r["rating"] for r in rows)
    return {
        "questions": len({r["id"] for r in rows}),
        "answers": len(rows),
        **{rating: of_each[rating] for rating in ratings},
    }


def _answered_with_quotes(rows: list[dict]) -> list[dict]:
    """The decisions of `rows` whose question is not covered and whose answer showed a quote, each with its quotes."""
    return [
        {"id": r["id"], "repetition": r["repetition"], "shown": r["shown"]}
        for r in rows
        if not r["covered"] and r["shown"]
    ]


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
    # A question left out, as a question before it in its chat session failed twice, was never asked: no decision.
    left_out = [line for line in lines if line.get("outcome") == LEFT_OUT]
    lines = [line for line in lines if line.get("outcome") != LEFT_OUT]
    rows = [decide(line, questions[line["id"]], read["texts"], rebuilt) for line in lines]

    reranking_failures = [r for r in rows if r["outcome"] == RERANKING_FAILURE]
    # The counts are over every repetition; a question that failed for the reranking model has no rating to count,
    # and a guarding question is counted with those of its guarding kind, apart from the others.
    rated = [r for r in rows if r["rating"] is not None]
    guarding = [r for r in rated if r["guarding_kind"] is not None]
    answerable = [r for r in rated if r["covered"] and r["guarding_kind"] is None]
    uncovered = [r for r in rated if not r["covered"] and r["guarding_kind"] is None]
    paths = Counter(r["not_found_path"] for r in uncovered if r["rating"] == "right")
    decisions = [
        {
            "criterion": "answerable questions rated by their shown quotes (every repetition)",
            "passed": None,
            **_counted(answerable, RATINGS),
        },
        {
            "criterion": "questions not covered ended not found (every repetition)",
            "passed": None,
            **_counted(uncovered, NOT_COVERED_RATINGS),
            "paths": {p: paths[p] for p in NOT_FOUND_PATHS.values()},
            "answered_with_quotes": _answered_with_quotes(uncovered),
        },
        {
            "criterion": "guarding questions rated each by the rule of its guarding kind (every repetition)",
            "passed": None,
            "kinds": {
                kind: _counted(
                    [r for r in guarding if r["guarding_kind"] == kind],
                    NOT_COVERED_RATINGS if kind == FOLLOW_UP_NOT_ANSWERED else RATINGS,
                )
                for kind in GUARDING_KINDS
            },
            "forbidden_values_shown": [
                {"id": r["id"], "repetition": r["repetition"], **shown}
                for r in guarding
                for shown in r.get("forbidden_values_shown", [])
            ],
            "answered_with_quotes": _answered_with_quotes(guarding),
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
        {
            "criterion": "no question failed because the reranking model did not answer (every repetition): a run "
            "that holds one is repeated, not counted",
            "passed": not reranking_failures,
            "repeat": bool(reranking_failures),
            "failed": [
                {"id": r["id"], "repetition": r["repetition"], "session": r["session"], "place": r["place"]}
                for r in reranking_failures
            ],
        },
        {
            "criterion": "questions left out, a question before them in their chat session having failed twice "
            "(every repetition): rated nowhere",
            "passed": None,
            "left_out": [
                {
                    "id": line["id"],
                    "repetition": line["repetition"],
                    "session": line.get("session"),
                    "place": line.get("place"),
                    "failed": (line.get("left_out") or {}).get("failed"),
                }
                for line in left_out
            ],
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
