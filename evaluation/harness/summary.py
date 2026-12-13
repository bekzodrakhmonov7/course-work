"""The summary across models and question sets (spec "Summary command", "Repetition agreement"; the spec of the complex
questions, "Stage 1: the evaluation": Summary, Figures a candidate is decided by): the decision files of several
quotes runs in markdown tables, a part to each question set and in it a column per model.

    uv run python -m evaluation.harness summary <quotes run folder> [<quotes run folder> ...] --out summary.md

A model is named by the answering model its ask run recorded (the ask run's run.toml, `answering_models`); the quotes
run's own `model` only when that ask run cannot be read. A question set is the question file a quotes run names, said
by the file's name. Runs of one model on one question set make one column, their repetitions taken in turn in the
order given: a run of three after a run of one holds repetitions 2 to 4.

Every figure is taken over every repetition: a share counts the answers of all of them. A question that failed because
the reranking model did not answer and a question left out count in no figure, time or agreement; each question set
says how many of each there were (`In no share`, a question counted once for every repetition), and a run marked to
repeat says so at the top.

The figures of one table: the ratings of the answerable questions; their key elements in the passages found, among
the sentences given and shown, each stage as the quotes suite's `lost_in` tells it (quotes_suite.LOST_IN): an element
whose `lost_in` leaves the stage open (a pair, read from the record alone, or null) is counted apart as unknown, never
as missing; the second figure, the key elements covered by a verified sentence, those of a decision that does not
tell it, as one written before the figure was, counted apart as unknown; the key elements lost at each of the three
stages, between two of them, and at an unknown stage (`lost_in` null); the fourth stage, the key elements shown
while every sentence naming them was removed, by reason (an element whose sentences were removed for two reasons
counts with each); the questions not covered that ended "not found", by path; the mean noise; the removed sentences by
reason; agreement between repetitions (the share of the questions answered in every repetition whose every repetition
has the same outcome, the same set of shown quotes, the same rating; "—" with one repetition); median and
90th-percentile first-words and total time; whether correct reaches 80% of the answerable questions (the target of
Table 12, and of every category).

The tables of a question set: the set whole, all hubs but the Lithuanian hub H6, and H6, none with a guarding
question; each category its decisions carry, with its target; the guarding questions as a group, without a target and
by guarding kind, those covered in part and those asking for a calculation its answerable questions and the follow-up
questions not answered its questions not covered; and, for each model, the four figures a candidate is decided by
(DECIDED_BY), of the set, of each category and of the guarding questions, over every repetition and of each
repetition, with the spread, the largest value of a repetition less the smallest. The comparison of two runs by these
figures is comparison.py.
"""

from __future__ import annotations

import json
import statistics
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from evaluation.harness.expected_quotes import normal
from evaluation.harness.measures import REMOVAL_REASONS
from evaluation.harness.quotes_suite import FOLLOW_UP_NOT_ANSWERED, RERANKING_FAILURE, SENTENCE_REMOVED, stages
from evaluation.questions.check_questions import CATEGORIES

H6 = "H6"
TARGET = 0.8
TARGET_FIGURE = "Target: correct ≥ 80% of answerable"
# The three stages an uncovered key element was lost in, as a decision tells them (`lost_in`, quotes_suite.LOST_IN),
# and the two values that leave it open between two of them, told where no rebuild matches the record.
LOST = {
    "not_in_found": "not in the passages found",
    "not_given": "found, not given",
    "not_shown": "given, not shown",
}
PAIRS = ("not_in_found_or_not_given", "not_given_or_not_shown")
# Why the sentences naming a shown quote were removed (`sentence_removed_for`, measures.REMOVAL_REASONS).
REMOVED_FOR = {
    "number": "removed by the number rule",
    "checking": "removed by the checking model",
    "unchecked": "left unchecked",
}


class SummaryRefused(RuntimeError):
    """The summary cannot be made from what it was given."""


def _model(folder: Path, description: dict) -> str:
    asked = Path(description.get("asked", ""))
    try:
        answering = tomllib.loads((asked / "run.toml").read_text(encoding="utf-8")).get("answering_models", {})
    except (OSError, tomllib.TOMLDecodeError):
        answering = {}
    names = sorted({f"{m['provider']}/{m['name']}" for m in answering.values()})
    return ", ".join(names) or description.get("model") or folder.name


@dataclass
class Runs:
    """The quotes runs of one answering model on one question set, as one: their folders and their rated decisions
    (`rows`), the repetitions of a later run numbered after those of the runs before it. Apart, as they count in no
    share: how many questions failed because the reranking model did not answer, and how many were left out, each
    counted once for every repetition it was so in; and the folders of the runs that are to repeat. Of the answers
    decided (`answers`), those that failed for the reranking model among them: of how many the sentences given were
    rebuilt and match the record (`rebuilt`), and of how many the rebuild does not match it (`mismatched`). And the
    questions the runs hold (`ids`), those left out and those that failed for the reranking model among them."""

    model: str
    questions: str
    folders: list[Path] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    repetitions: int = 0
    reranking_failures: int = 0
    left_out: int = 0
    to_repeat: list[Path] = field(default_factory=list)
    answers: int = 0
    rebuilt: int = 0
    mismatched: int = 0
    ids: set[str] = field(default_factory=set)


def read_runs(folders: list[Path]) -> list[Runs]:
    """The quotes runs in `folders`, those of one model on one question set taken together, in the order first given.
    The question set is the question file the quotes run names."""
    runs: dict[tuple[str, str], Runs] = {}
    for folder in map(Path, folders):
        description = tomllib.loads((folder / "run.toml").read_text(encoding="utf-8"))
        if description.get("suite") != "quotes":
            raise SummaryRefused(f"{folder} is no run of the quotes suite")
        lines = (folder / "quotes.jsonl").read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines if line.strip()]
        decisions = json.loads((folder / "decisions.json").read_text(encoding="utf-8"))
        rated = [r for r in rows if r["outcome"] != RERANKING_FAILURE]
        model, questions = _model(folder, description), description.get("questions", "")
        run = runs.setdefault((model, questions), Runs(model, questions))
        offset = run.repetitions
        run.rows += [{**r, "repetition": r["repetition"] + offset} for r in rated]
        run.repetitions = offset + max((r["repetition"] for r in rows), default=0)
        run.reranking_failures += len(rows) - len(rated)
        left_out = [question for decision in decisions for question in decision.get("left_out", ())]
        run.left_out += len(left_out)
        run.ids |= {r["id"] for r in rows} | {question["id"] for question in left_out}
        run.answers += len(rows)
        run.rebuilt += sum(r.get("sentences_given") == "rebuilt" for r in rows)
        run.mismatched += sum(r.get("sentences_given") == "mismatched" for r in rows)
        if len(rated) < len(rows) or any(decision.get("repeat") for decision in decisions):
            run.to_repeat.append(folder)
        run.folders.append(folder)
    return list(runs.values())


def question_sets(runs: list[Runs]) -> dict[str, list[Runs]]:
    """The runs by question set, in the order first given: a set is named by its question file's name, and by the
    whole path where two question files of the runs share a name."""
    paths = list(dict.fromkeys(run.questions for run in runs))
    names = [Path(path).name or "(question file not recorded)" for path in paths]
    named = {path: name if names.count(name) == 1 else path for path, name in zip(paths, names)}
    return {named[path]: [run for run in runs if run.questions == path] for path in paths}


def _share(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else f"{part}/{whole} (—)"


def _known_share(told: list[bool | None]) -> str:
    """The share of `told` that is True, and how many are unknown (None)."""
    unknown = sum(t is None for t in told)
    return _share(sum(t is True for t in told), len(told)) + (f"; {unknown} unknown" if unknown else "")


def _in_a_verified_sentence(elements: list[dict]) -> str:
    """The second figure: the share of the key elements `elements` that a verified sentence names, and how many it
    is not told of, as of a decision written before the figure was. Where it is told of none, the share has no
    value: none was found uncovered."""
    told = [e.get("in_verified_sentence") for e in elements]
    if told and all(t is None for t in told):
        return f"0/{len(told)} (—); {len(told)} unknown"
    return _known_share(told)


def _seconds(values: list[float], quantile: float) -> str:
    values = sorted(v for v in values if v is not None)
    if not values:
        return "—"
    if len(values) == 1:
        return f"{values[0] / 1000:.1f}"
    position = statistics.quantiles(values, n=100, method="inclusive")[round(quantile * 100) - 1]
    return f"{position / 1000:.1f}"


def times(rows: list[dict]) -> dict[str, str]:
    """The median and the 90th percentile of the time to the first words and in all, over the answers of `rows`."""
    return {
        "First words, median (s)": _seconds([r.get("first_words_ms") for r in rows], 0.5),
        "First words, 90th percentile (s)": _seconds([r.get("first_words_ms") for r in rows], 0.9),
        "Total, median (s)": _seconds([r.get("total_ms") for r in rows], 0.5),
        "Total, 90th percentile (s)": _seconds([r.get("total_ms") for r in rows], 0.9),
    }


def _agreement(rows: list[dict], repetitions: int) -> dict[str, str]:
    if repetitions < 2:
        return {"Same outcome": "—", "Same shown quotes": "—", "Same rating": "—"}
    by_question: dict[str, list[dict]] = {}
    for r in rows:
        by_question.setdefault(r["id"], []).append(r)
    # A question left out or failed for the reranking model in a repetition has no answer there to be like another.
    by_question = {id: answers for id, answers in by_question.items() if len(answers) == repetitions}

    def alike(key) -> str:
        same = sum(len({key(r) for r in answers}) == 1 for answers in by_question.values())
        return _share(same, len(by_question))

    shown = lambda r: frozenset(normal(q["text"]) for q in r["shown"])  # noqa: E731
    return {
        "Same outcome": alike(lambda r: r["outcome"]),
        "Same shown quotes": alike(shown),
        "Same rating": alike(lambda r: r["rating"]),
    }


def _figures(rows: list[dict], repetitions: int) -> dict[str, str]:
    answerable = [r for r in rows if r["covered"]]
    uncovered = [r for r in rows if not r["covered"]]
    elements = [e for r in answerable for e in r.get("elements", [])]
    shown = sum(e["covered_by"] is not None for e in elements)
    lost = Counter(e["lost_in"] for e in elements)
    found, given = zip(*map(stages, elements)) if elements else ((), ())
    correct = sum(r["rating"] == "correct" for r in answerable)
    not_found = [r for r in uncovered if r["outcome"] == "not_found"]
    figures = {
        "Answerable questions": str(len({r["id"] for r in answerable})),
        "Correct": _share(correct, len(answerable)),
        "Partially correct": _share(sum(r["rating"] == "partially_correct" for r in answerable), len(answerable)),
        "Incorrect": _share(sum(r["rating"] == "incorrect" for r in answerable), len(answerable)),
        "Key elements in the passages found": _known_share(list(found)),
        "Key elements among the sentences given": _known_share(list(given)),
        "Key elements shown": _share(shown, len(elements)),
        "Key elements covered by a verified sentence": _in_a_verified_sentence(elements),
        **{f"Key elements lost: {stage}": str(lost[value]) for value, stage in LOST.items()},
        "Key elements lost: one of two stages, no matching rebuild": str(sum(lost[pair] for pair in PAIRS)),
        "Key elements lost at an unknown stage": str(
            sum(e["covered_by"] is None and e["lost_in"] is None for e in elements)
        ),
        "Key elements shown, every sentence naming them removed": str(lost[SENTENCE_REMOVED]),
        **{
            f"… {why}": str(sum(reason in e.get("sentence_removed_for", ()) for e in elements))
            for reason, why in REMOVED_FOR.items()
        },
        "Not covered, ended not found": _share(len(not_found), len(uncovered)),
        "… below the relevance limit": str(sum(r["not_found_path"] == "relevance_limit" for r in not_found)),
        "… no quote shown": str(sum(r["not_found_path"] == "no_quote_shown" for r in not_found)),
        "Mean noise per answerable question": (
            f"{statistics.mean(r.get('noise', 0) for r in answerable):.2f}" if answerable else "—"
        ),
        **{
            f"Removed sentences: {reason}": str(sum(r["removed"].get(reason, 0) for r in rows))
            for reason in REMOVAL_REASONS
        },
        "Repetitions": str(repetitions),
        **_agreement(rows, repetitions),
        **times(rows),
        TARGET_FIGURE: (("met" if correct >= TARGET * len(answerable) else "not met") if answerable else "—"),
    }
    return figures


def _guarding_figures(rows: list[dict], repetitions: int) -> dict[str, str]:
    """The figures of the guarding questions as a group, and by guarding kind. Those covered in part and those asking
    for a calculation are its answerable questions, the follow-up questions not answered its questions not covered,
    as the question check holds every question file to. The group has no target."""
    figures = _figures(rows, repetitions)
    del figures[TARGET_FIGURE]
    part, calculation, not_answered = (
        [r for r in rows if r["guarding_kind"] == kind]
        for kind in ("covered_in_part", "calculation", FOLLOW_UP_NOT_ANSWERED)
    )
    return {
        **figures,
        "Covered in part: correct": _share(sum(r["rating"] == "correct" for r in part), len(part)),
        "Calculation: correct": _share(sum(r["rating"] == "correct" for r in calculation), len(calculation)),
        "Calculation: answers showing a forbidden value": str(
            sum(bool(r.get("forbidden_values_shown")) for r in calculation)
        ),
        "Follow-up question not answered: ended not found": _share(
            sum(r["rating"] == "right" for r in not_answered), len(not_answered)
        ),
    }


def is_guarding(row: dict) -> bool:
    """Whether a decision is of a guarding question, which counts in no figure of a category, a hub or its set."""
    return row.get("guarding_kind") is not None


@dataclass(frozen=True)
class Share:
    """`part` of `whole`; a share of nothing has no value."""

    part: int
    whole: int

    @property
    def value(self) -> Fraction | None:
        return Fraction(self.part, self.whole) if self.whole else None

    def __str__(self) -> str:
        return _share(self.part, self.whole)


# The four figures a candidate is decided by (the spec of the complex questions, "Figures a candidate is decided
# by"), each by the decisions it is a share of and those of them it counts. A question not covered was answered when
# its answer ended as one: not when it ended "not found", failed or was stopped.
CORRECT = "Correct, of the answerable"
INCORRECT = "Incorrect, of the answerable"
NOT_FOUND = "Ended not found, of the answerable"
ANSWERED = "Answered, of the not covered"
DECIDED_BY = {
    CORRECT: (lambda r: r["covered"], lambda r: r["rating"] == "correct"),
    INCORRECT: (lambda r: r["covered"], lambda r: r["rating"] == "incorrect"),
    NOT_FOUND: (lambda r: r["covered"], lambda r: r["outcome"] == "not_found"),
    ANSWERED: (lambda r: not r["covered"], lambda r: r["outcome"] == "answered"),
}
THE_SET = "the set"
GUARDING = "guarding questions"


def category_of(name: str) -> str:
    """What the figures of the category `name` are said to be of."""
    return f"category {name}"


def decided_by(rows: list[dict]) -> dict[str, Share]:
    """The four figures a candidate is decided by, of the decisions `rows`."""
    return {
        figure: Share(sum(counted(r) for r in rows if of(r)), sum(of(r) for r in rows))
        for figure, (of, counted) in DECIDED_BY.items()
    }


def by_repetition(rows: list[dict], repetitions: int) -> list[dict[str, Share]]:
    """The four figures of each repetition of the decisions `rows`, the first repetition first."""
    return [decided_by([r for r in rows if r["repetition"] == n]) for n in range(1, repetitions + 1)]


def spread(shares: list[Share]) -> Fraction | None:
    """The spread of a figure between repetitions: the largest value of a repetition less the smallest. None where
    fewer than two repetitions have a value."""
    values = [share.value for share in shares if share.value is not None]
    return max(values) - min(values) if len(values) > 1 else None


def points(difference: Fraction | None) -> str:
    """A difference of two shares, in percentage points."""
    return "—" if difference is None else f"{float(difference) * 100:.1f} pp"


def scopes(rows: list[dict]) -> dict[str, list[dict]]:
    """What the four figures are given of, each with its decisions of `rows`: the set, without its guarding
    questions; each category it holds; and its guarding questions as a group, where it holds any."""
    made = {THE_SET: [r for r in rows if not is_guarding(r)]}
    for name in CATEGORIES:
        if of_category := [r for r in rows if r.get("category") == name]:
            made[category_of(name)] = of_category
    if guarding := [r for r in rows if is_guarding(r)]:
        made[GUARDING] = guarding
    return made


def _decided_by_table(run: Runs) -> str:
    """One markdown table of the four figures of a model's runs of a question set: of the set, of each category and
    of the guarding questions, over every repetition and of each, with the spread."""
    numbers = range(1, run.repetitions + 1)
    lines = [
        "| Of | Figure | Every repetition | " + " | ".join(f"Repetition {n}" for n in numbers) + " | Spread |",
        "|---" * (run.repetitions + 4) + "|",
    ]
    for of, rows in scopes(run.rows).items():
        every, each = decided_by(rows), by_repetition(rows, run.repetitions)
        for figure in DECIDED_BY:
            of_each = [repetition[figure] for repetition in each]
            cells = [of, figure, every[figure], *of_each, points(spread(of_each))]
            lines.append("| " + " | ".join(map(str, cells)) + " |")
    return "\n".join(lines) + "\n"


def _in_no_share(run: Runs) -> dict[str, str]:
    """How many questions of a model's runs count in no share, a question once for every repetition."""
    return {
        "Left out, a question before them in their chat session having failed twice": str(run.left_out),
        "Failed because the reranking model did not answer: no wrong answers": str(run.reranking_failures),
    }


def _table(runs: list[Runs], keep, figures=_figures) -> str:
    """One markdown table, a column per model: the figures of the decisions of each of `runs` that `keep` keeps."""
    return _columns({run.model: figures([r for r in run.rows if keep(r)], run.repetitions) for run in runs})


def _columns(columns: dict[str, dict[str, str]]) -> str:
    """One markdown table of figures, a column per model."""
    names = list(columns)
    lines = ["| Figure | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]
    for figure in next(iter(columns.values())):
        lines.append(f"| {figure} | " + " | ".join(columns[n][figure] for n in names) + " |")
    return "\n".join(lines) + "\n"


def _question_set(name: str, runs: list[Runs]) -> str:
    """The part of the summary of one question set, a column per model."""
    rows = [r for run in runs for r in run.rows]
    categories = [c for c in CATEGORIES if any(r.get("category") == c for r in rows)]
    guarding = any(map(is_guarding, rows))
    return (
        f"## Question set {name}\n\n"
        f"### Every hub\n\n{_table(runs, lambda r: not is_guarding(r))}\n"
        f"### All hubs but {H6}\n\n{_table(runs, lambda r: not is_guarding(r) and r['hub'] != H6)}\n"
        f"### {H6} (Lithuanian)\n\n{_table(runs, lambda r: not is_guarding(r) and r['hub'] == H6)}\n"
        + "".join(f"### Category {c}\n\n{_table(runs, lambda r, c=c: r.get('category') == c)}\n" for c in categories)
        + (f"### Guarding questions\n\n{_table(runs, is_guarding, _guarding_figures)}\n" if guarding else "")
        + f"### In no share\n\n{_columns({run.model: _in_no_share(run) for run in runs})}\n"
        + "".join(
            f"### The figures a candidate is decided by: {run.model}\n\n{_decided_by_table(run)}\n" for run in runs
        )
    )


def to_repeat(run: Runs, questions: str) -> str:
    """The line that says a model's runs of the question set named `questions` hold a run to repeat; nothing where
    they hold none."""
    if not run.to_repeat:
        return ""
    folders = ", ".join(f"`{folder}`" for folder in run.to_repeat)
    return (
        f"**To repeat: {run.model} on {questions}.** {run.reranking_failures} of its questions failed because the "
        f"reranking model did not answer; a run that holds one is repeated, not counted ({folders}).\n\n"
    )


def summary(folders: list[Path]) -> str:
    """The markdown summary of the quotes runs in `folders`."""
    runs = read_runs(folders)
    if not runs:
        raise SummaryRefused("No quotes run was given")
    sets = question_sets(runs)
    sources = "".join(
        f"- {run.model}, {name}: " + "; ".join(f"`{f / 'decisions.json'}`, `{f / 'quotes.jsonl'}`" for f in run.folders)
        + "\n"
        for name, of_set in sets.items()
        for run in of_set
    )
    return (
        "# Answers rated by their quotes: the models compared\n\n"
        + "".join(to_repeat(run, name) for name, of_set in sets.items() for run in of_set)
        + "Every figure is taken over every repetition of a model's runs of a question set: a share counts the answers "
        "of all of them, and the times are those of every answer. A question left out and a question that failed "
        "because the reranking model did not answer count in no figure; each question set says how many there were. "
        "A spread is the largest value of a repetition less the smallest, in percentage points (pp).\n\n"
        + "".join(_question_set(name, of_set) for name, of_set in sets.items())
        + f"## Decision files\n\n{sources}"
    )


def add_command(commands) -> None:
    """The `summary` command."""
    made = commands.add_parser(
        "summary", help="the figures of several quotes runs, per question set and model, in markdown tables"
    )
    made.add_argument("folders", nargs="+", help="the run folders of the quotes suite")
    made.add_argument("--out", required=True, help="the markdown file written")
    made.set_defaults(command_function=_write)


def _write(args) -> int:
    try:
        made = summary([Path(f) for f in args.folders])
    except (SummaryRefused, OSError, tomllib.TOMLDecodeError, json.JSONDecodeError) as refused:
        print(f"Stopped: {refused}", file=sys.stderr)
        return 1
    Path(args.out).write_text(made, encoding="utf-8")
    print(f"Summary: {args.out}")
    return 0
