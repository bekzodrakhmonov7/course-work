"""The measuring commands of the harness (ticket 06), over the run folders of `ask`:

    passages --folder <ask run>        the texts of the passages given to the model, read in the API container right
                                       after the run (passages.json)
    measure --folder <ask run>         source hit rate, the "not found" share, the times, the sentences removed by
                                       reason (CSV per answer, JSON summary)
    faithfulness --folder <ask run>    faithfulness with Ragas and Claude Opus 5.5; run with
                                       `uv run --with ragas==0.4.4 python -m evaluation.harness faithfulness ...`
    sheets --run D3sheets --first <local run> --second <cloud run>
                                       the raters' sheets and the key under evaluation/runs/<run>/sheets/
    rating --sheets <that folder>      correctness from sheet A, the agreement once sheet B is marked, and the
                                       model's own correctness and the answers rescued by quotes once sheet M is

Each writes into the run folder it is given; every measure's summary names its criterion and verdict."""

from __future__ import annotations

import csv
import json
import sys
import tomllib
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from evaluation.harness.faithfulness import faithfulness, judge_environment, ragas_judge
from evaluation.harness.measures import not_found_share, read_questions, removed_sentences, source_hit_rate, times
from evaluation.harness.passages import DEFAULT_API_PYTHON, PassagesFailed, obtain, requests_of
from evaluation.harness.rating import second_rater_sample
from evaluation.harness.sheets import Run, agreement_of_sheets, correctness, make_sheets, own_sentences

SEED_NAMES = ("sample_seed", "seed_a", "seed_b")


class MeasuringRefused(RuntimeError):
    """A measuring command cannot run on what it was given."""


def add_commands(commands, *, evaluation: Path, commit, run_folder) -> None:
    """The measuring commands; `commit` and `run_folder` are the harness's."""
    passages = commands.add_parser("passages", help="read the texts of the passages given to the model of a run")
    passages.add_argument("--folder", required=True, help="the run folder of `ask`")
    passages.add_argument(
        "--api-python", default=DEFAULT_API_PYTHON, help="the command that runs Python in the API container"
    )
    passages.set_defaults(command_function=_guarded(_passages))

    measure = commands.add_parser("measure", help="source hit rate, the not-found share and the times of a run")
    measure.add_argument("--folder", required=True, help="the run folder of `ask`")
    measure.set_defaults(command_function=_guarded(_measure))

    judged = commands.add_parser("faithfulness", help="faithfulness of a run with Ragas and Claude Opus 5.5")
    judged.add_argument("--folder", required=True, help="the run folder of `ask`, its passages read")
    judged.set_defaults(command_function=_guarded(_faithfulness))

    sheets = commands.add_parser("sheets", help="the raters' sheets and the key of the first runs of both models")
    sheets.add_argument("--run", required=True, help="the run's name, e.g. D3sheets; names the run folder")
    sheets.add_argument("--first", required=True, help="the run folder of `ask` with the local model")
    sheets.add_argument("--second", required=True, help="the run folder of `ask` with the cloud model")
    sheets.add_argument("--seeds", default=str(evaluation / "harness" / "seeds.json"), help="the committed seeds")
    for name in SEED_NAMES:
        sheets.add_argument(f"--{name.replace('_', '-')}", type=int, dest=name, help="instead of the seeds file's")
    sheets.add_argument("--runs", default=str(evaluation / "runs"), help="where run folders are made")
    sheets.set_defaults(command_function=_guarded(partial(_sheets, commit=commit, run_folder=run_folder)))

    rated = commands.add_parser("rating", help="correctness from sheet A, and the agreement of sheets A and B")
    rated.add_argument("--sheets", required=True, help="the sheets folder of a run of `sheets`")
    rated.add_argument("--questions", default=str(evaluation / "questions" / "questions.toml"))
    rated.set_defaults(command_function=_guarded(_rating))


def _guarded(command):
    def run(args) -> int:
        try:
            return command(args)
        except (MeasuringRefused, PassagesFailed, ValueError) as refused:
            print(f"Stopped: {refused}", file=sys.stderr)
            return 1

    return run


# Reading a run folder ---------------------------------------------------------------------------------------------


def _answers(folder: Path) -> list[dict]:
    path = folder / "answers.jsonl"
    if not path.exists():
        raise MeasuringRefused(f"{folder} holds no answers.jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _description(folder: Path) -> dict:
    return tomllib.loads((folder / "run.toml").read_text(encoding="utf-8"))


def _identifiers(folder: Path) -> dict:
    return json.loads((Path(_description(folder)["load"]) / "identifiers.json").read_text(encoding="utf-8"))


def _questions(folder: Path) -> dict[str, dict]:
    return read_questions(Path(_description(folder)["questions"]))


def _write(folder: Path, name: str, rows: list[dict], summary: dict) -> None:
    """A measure: its rows as `name`.csv, its summary as `name`.json."""
    with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as file:
        if rows:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    (folder / f"{name}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")


def _now() -> str:
    return f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}"


# The commands -----------------------------------------------------------------------------------------------------


def _passages(args) -> int:
    folder = Path(args.folder)
    answers = _answers(folder)
    requests = requests_of(answers, _identifiers(folder))
    read = obtain(requests, args.api_python)
    not_read = []
    for asked in requests:
        texts = read["texts"].get(asked["key"], {})
        if missing := [i for i in asked["passage_ids"] if i not in texts]:
            not_read.append({"key": asked["key"], "passage_ids": missing})
    written = {**read, "read_at": _now(), "not_read": not_read}
    (folder / "passages.json").write_text(json.dumps(written, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Read the passages of {len(requests)} answers; {len(not_read)} with ids not read. {folder / 'passages.json'}")
    return 0


def _measure(args) -> int:
    folder = Path(args.folder)
    answers, questions = _answers(folder), _questions(folder)
    _write(folder, "source_hit_rate", *source_hit_rate(answers, questions, _identifiers(folder)["items"]))
    _write(folder, "not_found", *not_found_share(answers, questions))
    _write(folder, "times", *times(answers, questions))
    _write(folder, "removed_sentences", *removed_sentences(answers, questions))
    print(f"Measured. Outputs: {folder}")
    return 0


def _faithfulness(args) -> int:
    folder = Path(args.folder)
    passages = folder / "passages.json"
    if not passages.exists():
        raise MeasuringRefused(f"{folder} holds no passages.json: run `passages` right after the run first")
    texts = json.loads(passages.read_text(encoding="utf-8"))["texts"]
    judge, named = ragas_judge()
    rows, summary = faithfulness(_answers(folder), texts, judge=judge, named={**named, "judged_at": _now()})
    _write(folder, "faithfulness", rows, summary)
    (folder / "judge_environment.txt").write_text(judge_environment(named["judge"]), encoding="utf-8")
    print(f"Judged. Outputs: {folder}")
    return 0


def _seeds(args) -> dict[str, int]:
    """The seeds the options give, else those of the committed seeds file; refused when one is in neither."""
    path = Path(args.seeds)
    committed = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    seeds = {name: getattr(args, name) if getattr(args, name) is not None else committed.get(name) for name in SEED_NAMES}
    if missing := [name for name, value in seeds.items() if value is None]:
        raise MeasuringRefused(f"no seed {', '.join(missing)}: neither given nor in {path}")
    return seeds


def _sheets(args, *, commit, run_folder) -> int:
    seeds = _seeds(args)
    runs = []
    for given in (args.first, args.second):
        folder = Path(given)
        runs.append(Run(folder.name, _description(folder)["model"], _answers(folder)))
    first = Path(args.first)
    questions = _questions(first)
    sample = second_rater_sample(Path(_description(first)["questions"]), seed=seeds["sample_seed"])
    folder = run_folder(Path(args.runs), args.run, commit(), datetime.now(UTC))
    make_sheets(runs, questions, sample=sample, seeds=seeds, out=folder / "sheets")
    print(
        "Sheets made. Commit sheet_A.xlsx, sheet_B.xlsx, sheet_M.xlsx and key.json.sha256; key.json only after sheets B"
        f" and M. {folder}"
    )
    return 0


def _rating(args) -> int:
    sheets = Path(args.sheets)
    questions = read_questions(Path(args.questions))
    _write(sheets.parent, "correctness", *correctness(sheets / "sheet_A.xlsx", sheets / "key.json", questions))
    try:
        found = agreement_of_sheets(sheets / "sheet_A.xlsx", sheets / "sheet_B.xlsx", sheets / "key.json")
    except ValueError as unmarked:
        print(f"No agreement yet: {unmarked}")
    else:
        (sheets.parent / "agreement.json").write_text(json.dumps(found, indent=2), encoding="utf-8")
    try:
        own = own_sentences(sheets / "sheet_A.xlsx", sheets / "sheet_M.xlsx", sheets / "key.json", questions)
    except ValueError as unmarked:
        print(f"No figures of the model's own sentences yet: {unmarked}")
    else:
        _write(sheets.parent, "model_sentences", *own)
    print(f"Rated. Outputs: {sheets.parent}")
    return 0
