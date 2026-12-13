"""The comparison of a candidate's run with the accepted state (the spec of the complex questions, "Stage 2: how a
candidate is decided"): each condition of "kept" printed as met or not.

    uv run python -m evaluation.harness compare --candidate <quotes run folder> [...]
            --accepted <quotes run folder> [...] --baseline <quotes run folder> [...]
            --categories follow_up [other_words ...]

It is given three runs, each as the folders of its quotes runs of one answering model on both question sets: the
candidate's, the accepted state's, and the baseline's, of which only the spread between repetitions is read; and the
candidate's categories. Of a run, the frozen set is the question set whose decisions carry neither a category nor a
guarding kind, the complex set the one whose decisions do. Runs of one model on one question set are taken together,
their repetitions in turn, as the summary takes them (summary.py).

Every figure is one of the four a candidate is decided by (summary.DECIDED_BY) and is taken over every repetition. A
difference of the candidate from the accepted state that is no larger than the baseline's spread of that same figure,
for the same set, category or guarding group, is no change, for a gain as for a loss: to rise or to fall is to differ
by more.

The conditions, each printed as met or not:

- the correct share rises in at least one of the candidate's categories;
- it falls in no category of the complex set;
- on the frozen set and on the guarding questions, each: the correct share does not fall, the incorrect share of
  answerable questions does not rise, answerable questions do not end "not found" more often, and questions not
  covered are not answered more often.

Under them, each figure a condition is of: the accepted state's value, the candidate's, the difference, the
baseline's spread it was held against and what it reads as (rise, fall or no change). Then the times of both runs,
which are reported and are no condition. Above them each run is named: its answering model and, of each question set,
its questions, its repetitions, its folders, how many of its questions count in no share, those left out and those
that failed because the reranking model did not answer, and of how many of its answers the sentences given were
rebuilt and match the record, and of how many the rebuild does not match it. A run marked to repeat says so at the
top: it is repeated, not counted.

A run counts only if no question of it failed for the reranking model and the harness's rebuild matches every record.
Where one of the three does not count, the line under the conditions says which and why, and does not say that every
condition is met, whatever each reads as. Said in a line of their own above the conditions, and compared all the same:
runs that are not of one answering model; and a candidate or a baseline that does not hold the questions the accepted
state holds of a set, as a run of fewer questions. A question left out or failed is held all the same.

Refused: a run of more than one answering model, or not on both sets; a category the question check does not know;
a figure the accepted state or the candidate has no question for; a baseline that gives no spread of a figure, as
one of a single repetition. The command ends with 0 once the comparison is printed, whatever the conditions say.
"""

from __future__ import annotations

import json
import sys
import tomllib
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from evaluation.harness.summary import (
    ANSWERED,
    CORRECT,
    GUARDING,
    INCORRECT,
    NOT_FOUND,
    THE_SET,
    Runs,
    Share,
    SummaryRefused,
    by_repetition,
    category_of,
    decided_by,
    is_guarding,
    points,
    question_sets,
    read_runs,
    scopes,
    spread,
    times,
    to_repeat,
)
from evaluation.questions.check_questions import CATEGORIES

RISE, FALL, NO_CHANGE = "rise", "fall", "no change"
FROZEN_SET, COMPLEX_SET = "frozen set", "complex set"
# What a figure may not do on the frozen set and on the guarding questions, with the condition's words.
NOT_WORSE = {
    CORRECT: (FALL, "the correct share does not fall"),
    INCORRECT: (RISE, "the incorrect share of answerable questions does not rise"),
    NOT_FOUND: (RISE, 'answerable questions do not end "not found" more often'),
    ANSWERED: (RISE, "questions not covered are not answered more often"),
}
RISES = "The correct share rises in at least one of the candidate's categories"
FALLS_NOWHERE = "The correct share falls in no category of the complex set"


@dataclass(frozen=True)
class Run:
    """One run on both question sets, by one answering model: what it is called here, and its quotes runs of the
    frozen set and of the complex set, each with its name."""

    said: str
    sets: dict[str, Runs]
    frozen: Runs
    complex: Runs

    @property
    def not_counted_for(self) -> list[str]:
        """Why the run does not count, in words that follow its name; nothing where it counts. A run counts only if
        no question of it failed for the reranking model and the harness's rebuild matches every record."""
        why = []
        if any(of_set.to_repeat for of_set in self.sets.values()):
            failures = sum(of_set.reranking_failures for of_set in self.sets.values())
            why.append(
                f"{failures} of its questions failed because the reranking model did not answer, and it is repeated"
            )
        if mismatched := sum(of_set.mismatched for of_set in self.sets.values()):
            why.append(f"the harness's rebuild does not match the record of {mismatched} of its answers")
        return why

    def of(self) -> dict[str, tuple[list[dict], int]]:
        """Everything a condition is of, the frozen set, each category and the guarding questions: each with its
        decisions and the repetitions of its question set."""
        of_complex = {of: rows for of, rows in scopes(self.complex.rows).items() if of != THE_SET}
        return {
            **{of: (rows, self.complex.repetitions) for of, rows in of_complex.items()},
            FROZEN_SET: (self.frozen.rows, self.frozen.repetitions),
        }


def _is_complex(runs: Runs) -> bool:
    return any(is_guarding(row) or row.get("category") for row in runs.rows)


def _run(said: str, folders: list[Path]) -> Run:
    """The run in `folders`, refused unless it is of one answering model on both question sets."""
    runs = read_runs(folders)
    models = sorted({of_one.model for of_one in runs})
    if len(models) != 1:
        raise SummaryRefused(f"{said} is not of one answering model: its folders hold {', '.join(models)}")
    sets = {name: of_set[0] for name, of_set in question_sets(runs).items()}
    frozen = [of_one for of_one in runs if not _is_complex(of_one)]
    complex_sets = [of_one for of_one in runs if _is_complex(of_one)]
    if len(frozen) != 1 or len(complex_sets) != 1:
        raise SummaryRefused(
            f"{said} is not one run on both question sets: its folders hold {len(frozen)} question set(s) whose "
            f"decisions carry neither a category nor a guarding kind, as the frozen set's, and {len(complex_sets)} "
            "whose decisions do, as the complex set's"
        )
    return Run(said, sets, frozen[0], complex_sets[0])


@dataclass(frozen=True)
class Line:
    """One figure of the candidate against the accepted state's, held against the baseline's spread of it."""

    accepted: Share
    candidate: Share
    difference: Fraction
    spread: Fraction

    @property
    def reads(self) -> str:
        """A difference no larger than the spread is no change; to rise or to fall is to differ by more."""
        if abs(self.difference) <= self.spread:
            return NO_CHANGE
        return RISE if self.difference > 0 else FALL


def _line(of: str, figure: str, candidate: Run, accepted: Run, baseline: Run) -> Line:
    """The line of `figure` of what `of` names; refused where a run cannot give its part of it."""
    values = []
    for run in (accepted, candidate):
        rows, _ = run.of().get(of, ([], 0))
        values.append(decided_by(rows)[figure])
        if values[-1].value is None:
            raise SummaryRefused(f'{run.said} holds no question to take "{figure}" of, for the {of}')
    rows, repetitions = baseline.of().get(of, ([], 0))
    between = spread([repetition[figure] for repetition in by_repetition(rows, repetitions)])
    if between is None:
        raise SummaryRefused(
            f'{baseline.said} gives no spread of "{figure}" for the {of}: it needs two repetitions that hold it'
        )
    before, after = values
    return Line(before, after, after.value - before.value, between)


def comparison(candidate: list[Path], accepted: list[Path], baseline: list[Path], categories: list[str]) -> str:
    """The markdown comparison of the candidate's run with the accepted state's, by the baseline's spread."""
    if unknown := [name for name in categories if name not in CATEGORIES]:
        raise SummaryRefused(f"{', '.join(unknown)} is no category: a category is one of {', '.join(CATEGORIES)}")
    runs = [_run("the candidate", candidate), _run("the accepted state", accepted), _run("the baseline", baseline)]
    of_candidate, of_accepted, of_baseline = runs
    held = [name for name in CATEGORIES if any(category_of(name) in run.of() for run in (of_candidate, of_accepted))]
    lines = {
        (category_of(name), CORRECT): _line(category_of(name), CORRECT, *runs)
        for name in dict.fromkeys([*categories, *held])
    }
    for of in (FROZEN_SET, GUARDING):
        lines |= {(of, figure): _line(of, figure, *runs) for figure in NOT_WORSE}

    conditions = {
        RISES: any(lines[(category_of(name), CORRECT)].reads == RISE for name in categories),
        FALLS_NOWHERE: all(lines[(category_of(name), CORRECT)].reads != FALL for name in held),
    }
    for of, said in ((FROZEN_SET, "Frozen set"), (GUARDING, "Guarding questions")):
        for figure, (worse, condition) in NOT_WORSE.items():
            conditions[f"{said}: {condition}"] = lines[(of, figure)].reads != worse
    not_met = sum(not met for met in conditions.values())
    # What is said under the conditions: that a run does not count, before how many conditions are not met; that
    # every condition is met only of runs that all count.
    closing = [
        f"**{run.said.capitalize()}'s run does not count: {'; '.join(run.not_counted_for)}.**"
        for run in runs
        if run.not_counted_for
    ]
    if not_met:
        closing.append(f"{not_met} of {len(conditions)} conditions not met.")
    elif not closing:
        closing.append("Every condition is met.")

    marked = [
        f"Of {run.said}: {to_repeat(of_set, name)}"
        for run in runs
        for name, of_set in run.sets.items()
        if of_set.to_repeat
    ]
    one_model = len({run.frozen.model for run in runs}) == 1
    # A figure of the candidate, and the baseline's spread of it, are held against the accepted state's of the same
    # questions: where a run holds others, the comparison says so and is printed all the same.
    other_questions = [
        f"**{run.said.capitalize()} and {of_accepted.said} do not hold the same questions of the {of}: "
        f"{len(theirs.ids - own.ids)} only {of_accepted.said} holds, {len(own.ids - theirs.ids)} only {run.said}."
        "**\n\n"
        for run in (of_candidate, of_baseline)
        for of, own, theirs in (
            (FROZEN_SET, run.frozen, of_accepted.frozen),
            (COMPLEX_SET, run.complex, of_accepted.complex),
        )
        if own.ids != theirs.ids
    ]
    return (
        "# A candidate's run compared with the accepted state\n\n"
        + "".join(marked)
        + "".join(f"- {run.said.capitalize()}: {_named(run)}\n" for run in runs)
        + f"- The candidate's categories: {', '.join(categories)}\n\n"
        + ("" if one_model else "**The three runs are not of one answering model.**\n\n")
        + "".join(other_questions)
        + "Every figure is taken over every repetition. A difference no larger than the baseline's spread of the same "
        "figure, for the same set, category or guarding group, is no change, for a gain as for a loss: to rise or to "
        "fall is to differ by more. Differences and spreads are in percentage points (pp).\n\n"
        '## The conditions of "kept"\n\n| Condition | |\n|---|---|\n'
        + "".join(f"| {condition} | {'met' if met else 'not met'} |\n" for condition, met in conditions.items())
        + "\n"
        + " ".join(closing)
        + "\n\n## The figures the conditions are of\n\n"
        "| Of | Figure | Accepted state | Candidate | Difference | Baseline's spread | Reads as |\n"
        + "|---" * 7
        + "|\n"
        + "".join(
            f"| {of} | {figure} | {line.accepted} | {line.candidate} | {float(line.difference) * 100:+.1f} pp | "
            f"{points(line.spread)} | {line.reads} |\n"
            for (of, figure), line in lines.items()
        )
        + "\n## Times (reported: they are no condition)\n\n| Time | Accepted state | Candidate |\n|---|---|---|\n"
        + _times("Frozen set", of_accepted.frozen, of_candidate.frozen)
        + _times("Complex set", of_accepted.complex, of_candidate.complex)
    )


def _times(said: str, accepted: Runs, candidate: Runs) -> str:
    """The lines of the times of a question set in both runs, over every answer rated."""
    after = times(candidate.rows)
    return "".join(
        f"| {said}: {time[0].lower()}{time[1:]} | {before} | {after[time]} |\n"
        for time, before in times(accepted.rows).items()
    )


def _named(run: Run) -> str:
    """A run's answering model and, of each question set, its questions, its repetitions, how many questions count
    in no share (a question once for every repetition), of how many answers the sentences given were rebuilt and
    match the record and of how many the rebuild does not, and its folders."""
    return f"{run.frozen.model}; " + "; ".join(
        f"{name}, {len(of_set.ids)} questions, {of_set.repetitions} repetitions, {of_set.left_out} left out, "
        f"{of_set.reranking_failures} failed for the reranking model, the sentences given rebuilt and matching the "
        f"record for {of_set.rebuilt} of {of_set.answers} answers, not matching for {of_set.mismatched}: "
        + ", ".join(f"`{folder}`" for folder in of_set.folders)
        for name, of_set in run.sets.items()
    )


def add_command(commands) -> None:
    """The `compare` command."""
    made = commands.add_parser(
        "compare", help='compare a candidate\'s run with the accepted state: each condition of "kept" as met or not'
    )
    made.add_argument("--candidate", nargs="+", required=True, help="the candidate's quotes runs, of both sets")
    made.add_argument("--accepted", nargs="+", required=True, help="the accepted state's quotes runs, of both sets")
    made.add_argument("--baseline", nargs="+", required=True, help="the baseline's quotes runs, read for the spread")
    made.add_argument("--categories", nargs="+", required=True, help="the candidate's categories")
    made.set_defaults(command_function=_print)


def _print(args) -> int:
    try:
        made = comparison(
            *([Path(folder) for folder in folders] for folders in (args.candidate, args.accepted, args.baseline)),
            args.categories,
        )
    except (SummaryRefused, OSError, tomllib.TOMLDecodeError, json.JSONDecodeError) as refused:
        print(f"Stopped: {refused}", file=sys.stderr)
        return 1
    print(made, end="")
    return 0
