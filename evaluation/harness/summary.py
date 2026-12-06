"""The summary across models (spec "Summary command", "Repetition agreement"): the decision files of several quotes
runs in one markdown table, a column per model, the Lithuanian hub H6 in a section of its own.

    uv run python -m evaluation.harness summary <quotes run folder> [<quotes run folder> ...] --out summary.md

A model is named by the answering model its ask run recorded (the ask run's run.toml, `answering_models`); the quotes
run's own `model` only when that ask run cannot be read. Runs of one model make one column, their repetitions taken in
turn in the order given: a run of three after a run of one holds repetitions 2 to 4.

Per model: the ratings of the answerable questions (first repetition); their key elements in the passages found, among
the sentences given and shown (first repetition), each stage as the quotes suite's `lost_in` tells it
(quotes_suite.LOST_IN): an element whose `lost_in` leaves the stage open (a pair, read from the record alone, or null)
is counted apart as unknown, never as missing, and the elements lost at an unknown stage (`lost_in` null) are counted
on their own; the questions not covered that ended "not found", by path; the mean noise; the removed sentences by
reason (first repetition); agreement between repetitions (the share of questions whose every repetition has the same
outcome, the same set of shown quotes, the same rating; "—" with one repetition); median and 90th-percentile
first-words and total time over every answer; whether correct reaches 80% of the answerable questions (the target of
Table 12).
"""

from __future__ import annotations

import json
import statistics
import sys
import tomllib
from pathlib import Path

from evaluation.harness.expected_quotes import normal
from evaluation.harness.measures import REMOVAL_REASONS
from evaluation.harness.quotes_suite import stages

H6 = "H6"
TARGET = 0.8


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


def _runs(folders: list[Path]) -> dict[str, dict]:
    """Per model, in the order first given: its run folders and its rows, repetitions renumbered in turn."""
    models: dict[str, dict] = {}
    for folder in map(Path, folders):
        description = tomllib.loads((folder / "run.toml").read_text(encoding="utf-8"))
        if description.get("suite") != "quotes":
            raise SummaryRefused(f"{folder} is no run of the quotes suite")
        lines = (folder / "quotes.jsonl").read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines if line.strip()]
        model = models.setdefault(_model(folder, description), {"folders": [], "rows": [], "repetitions": 0})
        offset = model["repetitions"]
        model["rows"] += [{**r, "repetition": r["repetition"] + offset} for r in rows]
        model["repetitions"] = offset + max((r["repetition"] for r in rows), default=0)
        model["folders"].append(folder)
    return models


def _share(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else f"{part}/{whole} (—)"


def _known_share(told: list[bool | None]) -> str:
    """The share of `told` that is True, and how many are unknown (None)."""
    unknown = sum(t is None for t in told)
    return _share(sum(t is True for t in told), len(told)) + (f"; {unknown} unknown" if unknown else "")


def _seconds(values: list[float], quantile: float) -> str:
    values = sorted(v for v in values if v is not None)
    if not values:
        return "—"
    if len(values) == 1:
        return f"{values[0] / 1000:.1f}"
    position = statistics.quantiles(values, n=100, method="inclusive")[round(quantile * 100) - 1]
    return f"{position / 1000:.1f}"


def _agreement(rows: list[dict], repetitions: int) -> dict[str, str]:
    if repetitions < 2:
        return {"Same outcome": "—", "Same shown quotes": "—", "Same rating": "—"}
    by_question: dict[str, list[dict]] = {}
    for r in rows:
        by_question.setdefault(r["id"], []).append(r)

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
    first = [r for r in rows if r["repetition"] == 1]
    answerable = [r for r in first if r["covered"]]
    uncovered = [r for r in first if not r["covered"]]
    elements = [e for r in answerable for e in r.get("elements", [])]
    shown = sum(e["covered_by"] is not None for e in elements)
    found, given = zip(*map(stages, elements)) if elements else ((), ())
    correct = sum(r["rating"] == "correct" for r in answerable)
    not_found = [r for r in uncovered if r["outcome"] == "not_found"]
    figures = {
        "Answerable questions": str(len(answerable)),
        "Correct": _share(correct, len(answerable)),
        "Partially correct": _share(sum(r["rating"] == "partially_correct" for r in answerable), len(answerable)),
        "Incorrect": _share(sum(r["rating"] == "incorrect" for r in answerable), len(answerable)),
        "Key elements in the passages found": _known_share(list(found)),
        "Key elements among the sentences given": _known_share(list(given)),
        "Key elements shown": _share(shown, len(elements)),
        "Key elements lost at an unknown stage": str(
            sum(e["covered_by"] is None and e["lost_in"] is None for e in elements)
        ),
        "Not covered, ended not found": _share(len(not_found), len(uncovered)),
        "… below the relevance limit": str(sum(r["not_found_path"] == "relevance_limit" for r in not_found)),
        "… no quote shown": str(sum(r["not_found_path"] == "no_quote_shown" for r in not_found)),
        "Mean noise per answerable question": (
            f"{statistics.mean(r.get('noise', 0) for r in answerable):.2f}" if answerable else "—"
        ),
        **{
            f"Removed sentences: {reason}": str(sum(r["removed"].get(reason, 0) for r in first))
            for reason in REMOVAL_REASONS
        },
        "Repetitions": str(repetitions),
        **_agreement(rows, repetitions),
        "First words, median (s)": _seconds([r.get("first_words_ms") for r in rows], 0.5),
        "First words, 90th percentile (s)": _seconds([r.get("first_words_ms") for r in rows], 0.9),
        "Total, median (s)": _seconds([r.get("total_ms") for r in rows], 0.5),
        "Total, 90th percentile (s)": _seconds([r.get("total_ms") for r in rows], 0.9),
        "Target: correct ≥ 80% of answerable": (
            ("met" if correct >= TARGET * len(answerable) else "not met") if answerable else "—"
        ),
    }
    return figures


def _table(models: dict[str, dict], keep) -> str:
    columns = {}
    for name, model in models.items():
        columns[name] = _figures([r for r in model["rows"] if keep(r)], model["repetitions"])
    names = list(columns)
    lines = ["| Figure | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]
    for figure in next(iter(columns.values())):
        lines.append(f"| {figure} | " + " | ".join(columns[n][figure] for n in names) + " |")
    return "\n".join(lines) + "\n"


def summary(folders: list[Path]) -> str:
    """The markdown summary of the quotes runs in `folders`."""
    models = _runs(folders)
    if not models:
        raise SummaryRefused("No quotes run was given")
    sources = "".join(
        f"- {name}: " + "; ".join(f"`{f / 'decisions.json'}`, `{f / 'quotes.jsonl'}`" for f in model["folders"]) + "\n"
        for name, model in models.items()
    )
    return (
        "# Answers rated by their quotes: the models compared\n\n"
        "Rated on the first repetition unless a figure says otherwise; times over every answer.\n\n"
        f"## All hubs but {H6}\n\n{_table(models, lambda r: r['hub'] != H6)}\n"
        f"## {H6} (Lithuanian)\n\n{_table(models, lambda r: r['hub'] == H6)}\n"
        f"## Decision files\n\n{sources}"
    )


def add_command(commands) -> None:
    """The `summary` command."""
    made = commands.add_parser("summary", help="compare the models of several quotes runs in one markdown table")
    made.add_argument("folders", nargs="+", help="the run folders of the quotes suite")
    made.add_argument("--out", required=True, help="the markdown file written")
    made.set_defaults(command_function=_write)


def _write(args) -> int:
    try:
        made = summary([Path(f) for f in args.folders])
    except (SummaryRefused, OSError, tomllib.TOMLDecodeError) as refused:
        print(f"Stopped: {refused}", file=sys.stderr)
        return 1
    Path(args.out).write_text(made, encoding="utf-8")
    print(f"Summary: {args.out}")
    return 0
