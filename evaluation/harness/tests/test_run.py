"""The run as one command on Linux, run.sh, in a dry run: it prints the chain of a run in order and runs none of it.
Docker and uv are invented commands on the PATH that would note being run."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "run.sh"
BASH = shutil.which("bash")
# With the group of the entry point's own imports (openpyxl), which a plain `uv sync` removes.
HARNESS = "uv run --group evaluation python -m evaluation.harness"
STACK = "-f compose.production.yaml -f compose.gpu.yaml"
COMPOSE = f"docker compose --env-file production.env {STACK}"
# What a run is given, but for its name's options: the load, the question file, its settings and its two limits.
GIVEN = [
    "--name", "B1", "--load", "load-folder", "--questions", "evaluation/questions/questions.toml",
    "--relevance-limit", "0.31", "--checking-limit", "0.62",
    "--setting", "sentences_given=12", "--setting", "passage_overlap_tokens=0",
]

pytestmark = pytest.mark.skipif(BASH is None, reason="no bash")


# An invented docker and an invented uv: each notes the command it was given, and fails when the command holds the
# words of FAILING. The uv makes the run folder that the harness's `ask` or `quotes` would make, and writes the file
# that its `settings` would write.
NOTED = (
    'echo "{tool} $*" >> "{ran}"\n'
    'case "{tool} $*" in *"${{FAILING:-no command fails}}"*) echo "it failed" >&2; exit 1 ;; esac\n'
)
RUN_FOLDER = (
    'command=$7 run= runs= out=\n'
    'while [ $# -gt 0 ]; do case $1 in --run) run=$2 ;; --runs) runs=$2 ;; --out) out=$2 ;; esac; shift; done\n'
    'case $command in\n'
    '    ask | quotes) mkdir "$runs/${run}_abc1234_2026-12-13" ;;\n'
    '    settings) echo "what is in force" > "$out" ;;\n'
    'esac\n'
)


def run(tmp_path, *options: str, environment: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """run.sh with `options`, its run folders under `tmp_path`, with a docker and a uv that note being run."""
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    for tool, does in (("docker", ""), ("uv", RUN_FOLDER)):
        noted = NOTED.format(tool=tool, ran=tmp_path / "ran.txt")
        (tools / tool).write_text(f"#!/bin/sh\n{noted}{does}", encoding="utf-8")
        (tools / tool).chmod(0o755)
    (tmp_path / "runs").mkdir(exist_ok=True)
    kept = {name: value for name, value in os.environ.items() if not name.startswith("WIKI_EVAL_")}
    return subprocess.run(
        [BASH, str(SCRIPT), *options, "--runs", str(tmp_path / "runs")],
        capture_output=True, text=True, encoding="utf-8",
        env={**kept, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", **(environment or {})},
    )


def chain(tmp_path, *options: str) -> list[str]:
    """The commands a dry run of a run prints, in order, having run none of them and written nothing."""
    done = run(tmp_path, *GIVEN, "--compose-files", STACK, "--dry-run", *options)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (tmp_path / "ran.txt").exists(), "a dry run ran a command"
    assert list((tmp_path / "runs").iterdir()) == [], "a dry run wrote into the run folders"
    return [line.removeprefix("> ") for line in done.stdout.splitlines() if line.startswith("> ")]


def link(line: str) -> str:
    """The link of the chain a printed command is: what is done to the installation, or the harness's command."""
    if line.startswith(HARNESS + " "):
        return line.removeprefix(HARNESS + " ").split()[0]
    assert line.startswith(COMPOSE + " "), line
    return line.removeprefix(COMPOSE + " ")


def test_the_dry_run_prints_the_chain_of_a_run_with_the_cloud_model_in_order_and_runs_none_of_it(tmp_path):
    lines = chain(tmp_path, "--repetitions", "3", "--cloud-model", "anthropic/claude-sonnet-5-5")

    # The installation brought to the commit, the settings and limits, then each model's asking, passages, sentences
    # given and rating, and the summary of both at the end.
    assert [link(line) for line in lines] == [
        "build", "run --rm migrate", "up --detach --wait",
        "settings",
        "ask", "passages", "sentences-given", "quotes",
        "ask", "passages", "sentences-given", "quotes",
        "summary",
    ]
    settings, local, cloud = lines[3], lines[4], lines[8]
    assert "--relevance-limit 0.31 --checking-limit 0.62" in settings
    assert "--setting sentences_given=12 --setting passage_overlap_tokens=0" in settings
    in_force = settings.split("--out ")[1].split()[0]
    load = "--load load-folder --questions evaluation/questions/questions.toml"
    assert f"--run B1local {load} --model default --repetitions 3 " in local and f"--in-force {in_force}" in local
    assert f"--run B1cloud {load} --model anthropic/claude-sonnet-5-5 --repetitions 1 " in cloud
    assert f"--in-force {in_force}" in cloud
    assert lines[5:8] == [
        f"{HARNESS} passages --folder <B1local>",
        f"{HARNESS} sentences-given --folder <B1local>",
        f"{HARNESS} quotes --run B1local-quotes --asked <B1local> --runs {tmp_path / 'runs'}",
    ]
    assert lines[9].endswith("passages --folder <B1cloud>") and "--asked <B1cloud>" in lines[11]
    assert lines[12].startswith(f"{HARNESS} summary <B1local-quotes> <B1cloud-quotes> --out {tmp_path / 'runs'}")


def test_a_run_names_the_neighbours_to_each_side_as_any_wiki_wide_setting_of_the_run(tmp_path):
    lines = chain(tmp_path, "--setting", "neighbours_each_side=1")

    settings = lines[3]
    assert link(settings) == "settings"
    assert "--setting passage_overlap_tokens=0 --setting neighbours_each_side=1" in settings
    # The file its settings are written to is the one every asking keeps in its run folder, read by the rebuild.
    in_force = settings.split("--out ")[1].split()[0]
    assert f"--in-force {in_force}" in lines[4] and link(lines[6]) == "sentences-given"


def test_without_the_cloud_model_the_run_asks_the_local_model_alone_and_needs_no_anthropic_key(tmp_path):
    lines = chain(tmp_path, "--repetitions", "3")

    assert [link(line) for line in lines] == [
        "build", "run --rm migrate", "up --detach --wait",
        "settings",
        "ask", "passages", "sentences-given", "quotes",
        "summary",
    ]
    assert "--model default --repetitions 3 " in lines[4]
    assert lines[8].startswith(f"{HARNESS} summary <B1local-quotes> --out ")
    assert not any("anthropic" in line.lower() for line in lines)
    assert "ANTHROPIC" not in SCRIPT.read_text(encoding="utf-8")


def test_a_run_starts_no_rebuild_of_the_search_index_no_check_of_expected_quotes_and_none_of_the_wikis_tests(tmp_path):
    lines = chain(tmp_path, "--cloud-model", "anthropic/claude-sonnet-5-5")

    # Every command of the chain is one of these: nothing of the harness but them, nothing else of Docker.
    assert {link(line) for line in lines} == {
        "build", "run --rm migrate", "up --detach --wait",
        "settings", "ask", "passages", "sentences-given", "quotes", "summary",
    }


def test_a_run_of_a_few_questions_asks_only_those_of_every_model(tmp_path):
    lines = chain(tmp_path, "--ids", "Q01,Q13,U01", "--cloud-model", "anthropic/claude-sonnet-5-5")

    asks = [line for line in lines if link(line) == "ask"]
    assert len(asks) == 2 and all("--ids Q01,Q13,U01" in ask and "--repetitions 1 " in ask for ask in asks)


@pytest.mark.parametrize("missing", ["--name", "--load", "--questions", "--relevance-limit", "--checking-limit"])
def test_a_run_that_does_not_name_all_it_needs_is_refused_before_anything_is_run(tmp_path, missing):
    at = GIVEN.index(missing)

    done = run(tmp_path, *GIVEN[:at], *GIVEN[at + 2:], "--compose-files", STACK, "--dry-run")

    assert done.returncode == 2
    assert missing in done.stderr and "> " not in done.stdout


def test_a_run_is_refused_without_the_files_of_the_installations_stack_or_the_administrators_password(tmp_path):
    no_stack = run(tmp_path, *GIVEN, "--dry-run")
    no_password = run(tmp_path, *GIVEN, "--compose-files", STACK)

    assert (no_stack.returncode, no_password.returncode) == (2, 2)
    assert "--compose-files" in no_stack.stderr and "WIKI_EVAL_ADMIN_PASSWORD" in no_password.stderr
    assert not (tmp_path / "ran.txt").exists()


def test_the_files_of_the_installations_stack_can_come_from_the_environment(tmp_path):
    done = run(tmp_path, *GIVEN, "--dry-run", environment={"WIKI_EVAL_COMPOSE_FILES": STACK})

    assert done.returncode == 0
    assert f"> {COMPOSE} build" in done.stdout.splitlines()


# The run itself, with an invented docker and an invented harness --------------------------------------------------


def ran(tmp_path, *options: str, failing: str | None = None) -> tuple[int, list[str]]:
    """A run that is no dry run: its exit code and the commands it ran, in order."""
    environment = {"WIKI_EVAL_ADMIN_PASSWORD": "a password", **({"FAILING": failing} if failing else {})}
    done = run(tmp_path, *GIVEN, "--compose-files", STACK, *options, environment=environment)
    noted = tmp_path / "ran.txt"
    return done.returncode, noted.read_text(encoding="utf-8").splitlines() if noted.exists() else []


def test_a_run_runs_its_chain_each_step_on_the_run_folder_the_step_before_it_made_and_logs_how_each_ended(tmp_path):
    code, commands = ran(tmp_path, "--cloud-model", "anthropic/claude-sonnet-5-5")

    runs = tmp_path / "runs"
    assert code == 0
    assert [link(command) for command in commands] == [
        "build", "run --rm migrate", "up --detach --wait",
        "settings",
        "ask", "passages", "sentences-given", "quotes",
        "ask", "passages", "sentences-given", "quotes",
        "summary",
    ]
    # Every ask is told what is in force by the file the settings were written to.
    in_force = commands[3].split("--out ")[1]
    assert commands[4].endswith(f"--in-force {in_force}") and commands[8].endswith(f"--in-force {in_force}")
    assert commands[5] == f"{HARNESS} passages --folder {runs}/B1local_abc1234_2026-12-13"
    assert commands[6] == f"{HARNESS} sentences-given --folder {runs}/B1local_abc1234_2026-12-13"
    assert commands[7].endswith(f"--asked {runs}/B1local_abc1234_2026-12-13 --runs {runs}")
    assert commands[11].endswith(f"--asked {runs}/B1cloud_abc1234_2026-12-13 --runs {runs}")
    assert commands[12].startswith(
        f"{HARNESS} summary {runs}/B1local-quotes_abc1234_2026-12-13 {runs}/B1cloud-quotes_abc1234_2026-12-13 --out "
    )
    (log,) = runs.glob("run_B1_*.log")
    assert log.read_text(encoding="utf-8").splitlines()[-13:] == [
        f"OK        {step}  (0 min)"
        for step in (
            "installation: images built", "installation: database migrated", "installation: up and waited for",
            "settings and limits",
            "ask B1local (default, x1)", "passages B1local", "sentences-given B1local", "quotes B1local-quotes",
            "ask B1cloud (anthropic/claude-sonnet-5-5, x1)", "passages B1cloud", "sentences-given B1cloud",
            "quotes B1cloud-quotes",
            "summary",
        )
    ]


def test_a_run_folder_of_the_same_name_made_before_the_run_is_not_taken_for_its_own(tmp_path):
    older = tmp_path / "runs" / "B1local_fffffff_2026-12-12"
    older.mkdir(parents=True)

    _, commands = ran(tmp_path)

    assert commands[5] == f"{HARNESS} passages --folder {tmp_path / 'runs'}/B1local_abc1234_2026-12-13"


@pytest.mark.parametrize(
    ("failing", "ran_before_it"), [("build", 0), ("run --rm migrate", 1), ("up --detach --wait", 2), ("settings", 3)]
)
def test_an_installation_not_brought_to_the_commit_or_a_refused_setting_stops_the_run_before_any_question_is_asked(
    tmp_path, failing, ran_before_it
):
    code, commands = ran(tmp_path, "--cloud-model", "anthropic/claude-sonnet-5-5", failing=failing)

    assert code == 1
    # The step that failed is the last one run.
    assert len(commands) == ran_before_it + 1 and failing in commands[-1]
    (log,) = (tmp_path / "runs").glob("run_B1_*.log")
    assert "FAILED(1)" in log.read_text(encoding="utf-8").splitlines()[-1]


def test_a_model_whose_asking_failed_is_not_rated_and_the_other_model_is_still_asked_and_summarised(tmp_path):
    code, commands = ran(tmp_path, "--cloud-model", "anthropic/claude-sonnet-5-5", failing="--run B1local ")

    assert code == 1
    assert [link(command) for command in commands[3:]] == [
        "settings", "ask", "ask", "passages", "sentences-given", "quotes", "summary",
    ]
    assert commands[-1].startswith(f"{HARNESS} summary {tmp_path / 'runs'}/B1cloud-quotes_abc1234_2026-12-13 --out ")


# A run asked for a rebuild of the search index ------------------------------------------------------------------------

REBUILD = f"{HARNESS} rebuild-search-index"
CHECK = f"{HARNESS} expected-quotes"


def test_the_dry_run_of_a_run_with_a_rebuild_shows_the_setting_the_rebuild_its_wait_and_the_check_in_their_places(
    tmp_path,
):
    done = run(tmp_path, *GIVEN, "--compose-files", STACK, "--dry-run", "--rebuild", "--repetitions", "3")
    printed = done.stdout.splitlines()
    lines = [line.removeprefix("> ") for line in printed if line.startswith("> ")]
    steps = [line.removeprefix("=== ").split("  (")[0] for line in printed if line.startswith("=== ")]

    assert done.returncode == 0 and not (tmp_path / "ran.txt").exists()
    # After the installation is at the commit and the settings are set, before the first question.
    assert [link(line) for line in lines] == [
        "build", "run --rm migrate", "up --detach --wait",
        "settings",
        "rebuild-search-index", "expected-quotes",
        "ask", "passages", "sentences-given", "quotes",
        "summary",
    ]
    settings, rebuild, check, ask = lines[3:7]
    assert "--setting passage_overlap_tokens=0" in settings
    in_force = settings.split("--out ")[1].split()[0]
    assert rebuild == f"{REBUILD} --in-force {in_force}"
    assert check == (
        f"{CHECK} --load load-folder --questions evaluation/questions/questions.toml --check --in-force {in_force}"
    )
    assert f"--in-force {in_force}" in ask
    # The steps as the run names them: the start of the rebuild and the wait for it are one command of the harness.
    assert steps[6:12:2] == [
        "settings and limits",
        "search index: rebuild started, and waited for until its work is done in every hub",
        "expected quotes of the question file checked against the passages as rebuilt",
    ]


def test_a_rebuild_can_be_asked_for_by_a_run_that_changes_no_indexing_setting(tmp_path):
    given = GIVEN[: GIVEN.index("--setting")]

    done = run(tmp_path, *given, "--compose-files", STACK, "--dry-run", "--rebuild")

    lines = [line.removeprefix("> ") for line in done.stdout.splitlines() if line.startswith("> ")]
    assert done.returncode == 0
    assert "--setting" not in lines[3]
    assert [link(line) for line in lines[3:7]] == ["settings", "rebuild-search-index", "expected-quotes", "ask"]


def test_a_run_asked_for_a_rebuild_starts_it_waits_for_it_and_checks_the_expected_quotes_before_the_first_question(
    tmp_path,
):
    code, commands = ran(tmp_path, "--rebuild", "--cloud-model", "anthropic/claude-sonnet-5-5")

    assert code == 0
    # Once for the run, whatever the number of its models.
    assert [link(command) for command in commands] == [
        "build", "run --rm migrate", "up --detach --wait",
        "settings",
        "rebuild-search-index", "expected-quotes",
        "ask", "passages", "sentences-given", "quotes",
        "ask", "passages", "sentences-given", "quotes",
        "summary",
    ]
    # The rebuild, the check and every ask are given the one file the settings were written to.
    in_force = commands[3].split("--out ")[1]
    assert commands[4] == f"{REBUILD} --in-force {in_force}"
    assert commands[5].endswith(f"--check --in-force {in_force}")
    assert commands[6].endswith(f"--in-force {in_force}") and commands[10].endswith(f"--in-force {in_force}")
    (log,) = (tmp_path / "runs").glob("run_B1_*.log")
    assert log.read_text(encoding="utf-8").splitlines()[-11:-9] == [
        "OK        search index: rebuild started, and waited for until its work is done in every hub  (0 min)",
        "OK        expected quotes of the question file checked against the passages as rebuilt  (0 min)",
    ]


def test_while_the_check_of_the_expected_quotes_fails_nothing_is_asked_and_the_run_keeps_what_the_check_printed(
    tmp_path,
):
    code, commands = ran(tmp_path, "--rebuild", "--cloud-model", "anthropic/claude-sonnet-5-5", failing=CHECK)

    assert code == 1
    assert [link(command) for command in commands[3:]] == ["settings", "rebuild-search-index", "expected-quotes"]
    (log,) = (tmp_path / "runs").glob("run_B1_*.log")
    logged = log.read_text(encoding="utf-8").splitlines()
    # What the failed command printed is in the run's log, and the run ends with the step that failed.
    assert "it failed" in logged
    assert logged[-1].startswith("FAILED(1) expected quotes of the question file checked")


def test_a_run_stopped_at_its_check_keeps_beside_its_log_the_file_of_what_it_set_and_rebuilt(tmp_path):
    code, commands = ran(tmp_path, "--rebuild", failing=CHECK)

    assert code == 1
    # The file the settings were written to and the rebuild and the check were told to: no run folder holds it.
    (kept,) = (tmp_path / "runs").glob("in_force_B1_*.json")
    assert commands[3].split("--out ")[1] == str(kept)
    assert kept.read_text(encoding="utf-8") == "what is in force\n"
    (log,) = (tmp_path / "runs").glob("run_B1_*.log")
    logged = log.read_text(encoding="utf-8").splitlines()
    summary = logged[next(at for at, line in enumerate(logged) if line.startswith("===== SUMMARY")):]
    assert f"What the run set and rebuilt, for a run that follows it (--rebuilt): {kept}" in summary


def test_a_run_that_rebuilt_and_asked_keeps_that_file_too_and_a_run_without_a_rebuild_keeps_none(tmp_path):
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()

    with_code, _ = ran(tmp_path / "with", "--rebuild")
    without_code, _ = ran(tmp_path / "without")

    assert (with_code, without_code) == (0, 0)
    assert len(list((tmp_path / "with" / "runs").glob("in_force_B1_*.json"))) == 1
    assert list((tmp_path / "without" / "runs").glob("in_force_*")) == []
    (log,) = (tmp_path / "without" / "runs").glob("run_B1_*.log")
    assert "--rebuilt" not in log.read_text(encoding="utf-8")


def test_a_run_that_follows_one_that_rebuilt_takes_its_rebuild_over_starts_none_and_checks_before_the_first_question(
    tmp_path,
):
    code, commands = ran(tmp_path, "--rebuilt", "runs/in_force_B1_2026-12-13_2000.json")

    assert code == 0
    assert [link(command) for command in commands[3:7]] == [
        "settings", "rebuild-search-index", "expected-quotes", "ask",
    ]
    (kept,) = (tmp_path / "runs").glob("in_force_B1_*.json")
    assert commands[4] == f"{REBUILD} --in-force {kept} --taken-from runs/in_force_B1_2026-12-13_2000.json"
    assert commands[5].endswith(f"--check --in-force {kept}") and commands[6].endswith(f"--in-force {kept}")
    (log,) = (tmp_path / "runs").glob("run_B1_*.log")
    assert "OK        search index: the rebuild an earlier run made taken over, none started  (0 min)" in (
        log.read_text(encoding="utf-8").splitlines()
    )


def test_the_dry_run_of_a_run_that_takes_a_rebuild_over_shows_it_in_the_place_of_the_start(tmp_path):
    lines = chain(tmp_path, "--rebuilt", "kept.json")

    assert [link(line) for line in lines[3:7]] == ["settings", "rebuild-search-index", "expected-quotes", "ask"]
    assert lines[4].endswith("--in-force <in-force> --taken-from kept.json")


def test_the_question_files_of_both_sets_are_checked_after_the_rebuild_before_either_is_asked(tmp_path):
    code, commands = ran(tmp_path, "--rebuild", "--also-check", "evaluation/questions/development.toml")

    assert code == 0
    assert [link(command) for command in commands[3:8]] == [
        "settings", "rebuild-search-index", "expected-quotes", "expected-quotes", "ask",
    ]
    (kept,) = (tmp_path / "runs").glob("in_force_B1_*.json")
    assert [command.removeprefix(f"{CHECK} --load load-folder ") for command in commands[5:7]] == [
        f"--questions evaluation/questions/questions.toml --check --in-force {kept}",
        f"--questions evaluation/questions/development.toml --check --in-force {kept}",
    ]


def test_while_the_check_of_either_sets_question_file_fails_nothing_is_asked_and_both_are_checked(tmp_path):
    first, first_commands = ran(
        tmp_path, "--rebuild", "--also-check", "development.toml", failing="--questions development.toml"
    )
    (tmp_path / "ran.txt").unlink()
    second, second_commands = ran(
        tmp_path, "--rebuild", "--also-check", "development.toml", failing="--questions evaluation/questions/q"
    )

    assert (first, second) == (1, 1)
    # The author is shown what both checks found in one run, whichever failed.
    for commands in (first_commands, second_commands):
        assert [link(command) for command in commands[3:]] == [
            "settings", "rebuild-search-index", "expected-quotes", "expected-quotes",
        ]


@pytest.mark.parametrize(
    ("options", "said"),
    [
        (["--rebuild", "--rebuilt", "kept.json"], "--rebuild and --rebuilt"),
        (["--also-check", "development.toml"], "--also-check goes with --rebuild or --rebuilt"),
    ],
)
def test_a_rebuild_both_started_and_taken_over_or_a_check_without_a_rebuild_is_refused_before_anything_is_run(
    tmp_path, options, said
):
    done = run(tmp_path, *GIVEN, "--compose-files", STACK, "--dry-run", *options)

    assert done.returncode == 2
    assert said in done.stderr and "> " not in done.stdout


def test_a_rebuild_that_is_not_started_or_whose_wait_fails_stops_the_run_before_the_check_and_any_question(tmp_path):
    code, commands = ran(tmp_path, "--rebuild", failing=REBUILD)

    assert code == 1
    assert [link(command) for command in commands[3:]] == ["settings", "rebuild-search-index"]
