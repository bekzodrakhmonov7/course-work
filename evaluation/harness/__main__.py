"""The harness of Chapter 4: a command-line client of the wiki's public API. Run from the repository's root.

    uv run python -m evaluation.harness load --dry-run [--with-injection-layer]
        prints the plan of the load (B1, Section 6), touching no installation

    uv run python -m evaluation.harness load --run D3 [--with-injection-layer]
        loads evaluation/fixture/fixture.toml into a fresh installation (`make demo` or `make test-build`, after
        `make admin` created the fixture's first system administrator, admin@kestrava.example, and `make trust` wrote
        wiki-root.crt); its password is read from WIKI_EVAL_ADMIN_PASSWORD or asked. Outputs go to
        evaluation/runs/<run>_<commit>_<date>/. A second load into the same installation is refused.

    uv run python -m evaluation.harness ask --run D3 --load evaluation/runs/<the load's folder>
            --questions evaluation/questions/questions.toml --model default [--repetitions 3] [--as newcomer]
        asks each question in a new chat session, the questions of one chat session of the file in order in one, as
        the account the file names (injection.toml: newcomer, or --as), with the answering model the hub administrator
        sets first ("default" or <provider>/<model>); every answer is a line of answers.jsonl in a new run folder,
        beside run.toml, ask.log and summary.json (ends, errors, missing records, limits waited out, questions left
        out) and, where a chat session was asked again, asked_again.jsonl. With `--in-force <the file of settings
        --out>`, run.toml keeps the settings the run named, with the value each had before, every wiki-wide setting in
        force and the two limits (named_settings, named_settings_before, wiki_wide_settings, limits) and, of a run
        with a rebuild of the search index, the rebuild and the result of each check of the expected quotes made
        after it (rebuild, expected_quotes_checks); nothing is asked under a file that says the rebuild failed for a
        version, or does not say for how many it failed, or a check failed. Once the questions are asked it keeps
        where each model ran, on the GPU or on the processor (where_models_ran), by what three commands print:
        ollama_ps.txt, gpu_processes.txt and model_processes.txt beside it (where_models_ran.py). `ask --resume <that
        folder>` goes on with it; where run.toml says what was in force, only with `--in-force`, the file of
        `settings` run again since the run last started, and only if that is in force still; where it says nothing
        of it, only without `--in-force`.

    uv run python -m evaluation.harness volume --seed 1 (--dry-run | --run D7)
        fills an installation with the generated test volume of run D7 (volume.py), loaded as the fixture is

    uv run python -m evaluation.harness handbook --out field-installation-handbook.pdf
        writes the 100-page text PDF of run D7 (handbook.py)

    uv run python -m evaluation.harness passages | measure | faithfulness | sheets | rating ...
        the measures and the raters' sheets of run D3 (measuring.py)

    uv run python -m evaluation.harness expected-quotes --load <the load's run folder> (--out <folder> | --check)
        proposes the expected quotes of the answerable questions from the stored passages, or checks the approved ones
        and, with `--in-force <the file of settings --out>`, tells that file the result, kept by question file
        (expected_quotes.py)

    uv run python -m evaluation.harness (leakage | records | injection) --run <name> --asked <ask run folder> ...
        the security suites (suites.py): each decides its criteria of Table 12 into a run folder of its own

    uv run python -m evaluation.harness sentences-given --folder <ask run folder>
        rebuilds, in the API container, the sentences the answering model was given for every answer, the chosen
        ones and their neighbours, with the numbers the run folder says were in force for the run, checked against
        its record: the scores and the marks in the order of the quote numbers (sentences_given.py)

    uv run python -m evaluation.harness quotes --run <name> --asked <ask run folder, its passages read>
        rates every answer by its shown quotes against the expected quotes (quotes_suite.py)

    uv run python -m evaluation.harness summary <quotes run folder> [...] --out summary.md
        the figures of several quotes runs in markdown tables, over every repetition: per question set and model,
        H6 apart, per category with its 80% target, the guarding questions as a group, and the four figures a
        candidate is decided by with their spread between repetitions (summary.py)

    uv run python -m evaluation.harness compare --candidate <quotes run folder> [...] --accepted <...> [...]
            --baseline <...> [...] --categories follow_up [...]
        compares a candidate's run with the accepted state's, each on both question sets, and prints each condition
        of "kept" as met or not, a difference no larger than the baseline's spread being no change (comparison.py)

    uv run python -m evaluation.harness settings --relevance-limit 0.31 --checking-limit 0.62
            [--setting <name>=<value> ...] --out in_force.json
        sets a run's wiki-wide settings, each by its name, and its two limits as a system administrator, and writes
        what is then in force, every group of wiki-wide settings of the administration page and both limits;
        with the value each named setting had before; `ask --in-force in_force.json` keeps it in the run folder
        (in_force.py)

    uv run python -m evaluation.harness rebuild-search-index --in-force in_force.json [--taken-from <kept file>]
        starts a rebuild of the search index as a system administrator, under the indexing settings the file says
        were set, and waits with no time limit until its work is done in every hub, printing how far it has come; the
        file is told of it, and the command ends with 1 where the rebuild of a version failed, by the work the
        installation's database holds as failed since the start. With `--taken-from`, the file an earlier run with a
        rebuild kept, none is started and that run's is taken over, where the checkout differs from the commit of
        that rebuild in the evaluation folder alone (search_index_rebuild.py)

    evaluation/harness/run.sh --name <run> --load <the load's folder> --questions <question file> ...
            [--rebuild | --rebuilt <kept file>] [--also-check <question file> ...]
        a whole run on Linux by one command: the installation brought to the commit, settings, with --rebuild the
        rebuild of the search index (with --rebuilt, an earlier run's taken over) and the check of the expected
        quotes, then ask, passages, sentences-given, quotes and summary in turn (run.sh; --dry-run prints the chain)
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from evaluation.harness import (
    asking,
    comparison,
    expected_quotes,
    in_force,
    search_index_rebuild,
    sentences_given,
    summary,
)
from evaluation.harness.cli import add_connection, admin_password, wiki_of
from evaluation.harness.fixture import check_layer, load_fixture, load_injection_layer
from evaluation.harness.loader import Loader, LoadRefused
from evaluation.harness.mail import MailCatcher
from evaluation.harness.measuring import add_commands as add_measuring
from evaluation.harness.plan import plan
from evaluation.harness.state_check import DEFAULT_PSQL
from evaluation.harness.suites import add_commands as add_security_suites
from evaluation.harness.volume import add_commands

EVALUATION = Path(__file__).resolve().parents[1]
ROOT = EVALUATION.parent


def commit() -> str:
    """The commit the harness runs on; "-dirty" when the repository has changes outside the run folders."""
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True)
    changes = subprocess.run(
        ["git", "status", "--porcelain", "--", ".", ":!evaluation/runs"], cwd=ROOT, capture_output=True, text=True
    )
    return head.stdout.strip() + ("-dirty" if changes.stdout.strip() else "")


def differing_outside_evaluation(commit: str = "HEAD") -> list[str]:
    """The files outside the evaluation folder in which the checkout, as it is, differs from `commit`: those changed
    since, committed or not, and those no commit holds. An installation is built from files outside that folder and
    cuts passages by them; the folder holds the harness, the question files and the run folders, which cut none.
    A `commit` the checkout does not know is a ValueError."""
    outside = ["--", ".", ":!evaluation"]
    known = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "--end-of-options", f"{commit}^{{commit}}"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if known.returncode:
        raise ValueError(f"no commit {commit} in {ROOT}")
    changed = subprocess.run(
        ["git", "diff", "--name-only", known.stdout.strip(), *outside], cwd=ROOT, capture_output=True, text=True,
        check=True,
    )
    held_by_no_commit = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", *outside], cwd=ROOT, capture_output=True, text=True,
        check=True,
    )
    return sorted({*changed.stdout.splitlines(), *held_by_no_commit.stdout.splitlines()})


def run_folder(runs: Path, run: str, commit: str, day: datetime) -> Path:
    folder = runs / f"{run}_{commit}_{day:%Y-%m-%d}"
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evaluation.harness", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("load", help="load the fixture into a fresh installation")
    load.add_argument("--run", help="the run's name, e.g. D3; names the run folder")
    load.add_argument("--dry-run", action="store_true", help="print the plan and stop")
    load.add_argument("--with-injection-layer", action="store_true", help="then load evaluation/injection/ (run D4)")
    add_connection(load, ROOT)
    load.add_argument(
        "--mail",
        default=os.environ.get("WIKI_EVAL_MAIL", "http://127.0.0.1:8025"),
        help="the mail catcher's address, or WIKI_EVAL_MAIL (default %(default)s)",
    )
    load.add_argument("--psql", default=DEFAULT_PSQL, help="the command the state check's query is given to")
    load.add_argument("--fixture", default=str(EVALUATION / "fixture" / "fixture.toml"))
    load.add_argument("--injection", default=str(EVALUATION / "injection" / "injection.toml"))
    load.add_argument("--runs", default=str(EVALUATION / "runs"), help="where run folders are made")
    asking.add_command(commands, EVALUATION)
    in_force.add_command(commands, root=ROOT, evaluation=EVALUATION)
    search_index_rebuild.add_command(
        commands, root=ROOT, evaluation=EVALUATION, commit=commit, differing=differing_outside_evaluation
    )
    expected_quotes.add_command(commands, evaluation=EVALUATION)
    sentences_given.add_command(commands)
    summary.add_command(commands)
    comparison.add_command(commands)
    add_commands(commands, root=ROOT, evaluation=EVALUATION, commit=commit, run_folder=run_folder)
    add_measuring(commands, evaluation=EVALUATION, commit=commit, run_folder=run_folder)
    add_security_suites(commands, root=ROOT, evaluation=EVALUATION, commit=commit, run_folder=run_folder)
    args = parser.parse_args(argv)
    if args.command == "ask":
        try:
            return asking.ask_command(args, at_commit=commit(), make_run_folder=run_folder)
        except (asking.AskingRefused, asking.QuestionFileError) as refused:
            print(f"The run stopped: {refused}", file=sys.stderr)
            return 1
    if hasattr(args, "command_function"):
        return args.command_function(args)

    fixture = load_fixture(Path(args.fixture))
    layer = load_injection_layer(Path(args.injection)) if args.with_injection_layer else ()
    check_layer(fixture, layer)
    steps = plan(fixture, layer=layer)

    if args.dry_run:
        for number, step in enumerate(steps, start=1):
            print(f"{number:>4} {step}")
        return 0
    if not args.run:
        parser.error("--run is needed unless --dry-run")

    password = admin_password(fixture.first_system_administrator.email)
    started, at_commit = datetime.now(UTC), commit()
    folder = run_folder(Path(args.runs), args.run, at_commit, started)
    written = {
        "run": args.run,
        "commit": at_commit,
        "started": f"{started:%Y-%m-%dT%H:%M:%SZ}",
        "url": args.url,
        "fixture": str(Path(args.fixture).resolve()),
    }
    (folder / "load.toml").write_text(
        "".join(f"{key} = {json.dumps(value)}\n" for key, value in written.items())
        + f"with_injection_layer = {str(args.with_injection_layer).lower()}\n",
        encoding="utf-8",
    )
    loader = Loader(
        fixture,
        layer=layer,
        run_folder=folder,
        wiki=wiki_of(args),
        mail=MailCatcher(args.mail),
        admin_password=password,
        psql=args.psql,
    )
    try:
        loader.run(steps)
    except LoadRefused as refused:
        print(f"The load stopped: {refused}", file=sys.stderr)
        return 1
    print(f"Loaded. Outputs: {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
