"""The overnight script, run with -DryRun: it prints the commands of the night in order and runs none of them."""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "overnight.ps1"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")

pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="no PowerShell")


def night(*switches: str) -> list[str]:
    done = subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-Load", "load-folder",
         "-DryRun", *switches],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return [line.removeprefix("> ") for line in done.stdout.splitlines() if line.startswith("> ")]


def harness(lines: list[str], command: str) -> list[str]:
    return [line for line in lines if line.startswith(f"uv run python -m evaluation.harness {command} ")]


def test_the_night_asks_every_model_rebuilds_and_rates_every_run_and_ends_with_the_summary():
    lines = night()

    asks = harness(lines, "ask")
    assert [a.split("--model ")[1].split()[0] for a in asks] == [
        "default", "default",
        "anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-5", "anthropic/claude-opus-5-5",
    ]
    assert [a.split("--repetitions ")[1].split()[0] for a in asks] == ["1", "2", "3", "3", "3"]
    assert all("--ids" not in a for a in asks)
    for command in ("passages", "sentences-given", "quotes"):
        assert len(harness(lines, command)) == 5
    for run in ("D3local", "D3local23", "D3haiku", "D3sonnet", "D3opus"):
        steps = [line for line in lines if f"<{run}>" in line or f"--run {run} " in line]
        assert [s.split()[5] for s in steps] == ["ask", "passages", "sentences-given", "quotes"], run
    summary = harness(lines, "summary")
    assert len(summary) == 1 and lines.index(summary[0]) > max(lines.index(q) for q in harness(lines, "quotes"))
    assert summary[0].split()[6:11] == ["<Q3local>", "<Q3local23>", "<Q3haiku>", "<Q3sonnet>", "<Q3opus>"]
    assert not harness(lines, "faithfulness") and not harness(lines, "sheets")
    assert any(line.startswith("uv run pytest") for line in lines)


def test_the_local_models_further_repetitions_can_be_skipped_and_the_cloud_models_chosen():
    lines = night("-SkipLocalRepetitions", "-CloudModels", "anthropic/claude-haiku-5-5,anthropic/claude-opus-5-5")

    asks = harness(lines, "ask")
    assert [a.split("--model ")[1].split()[0] for a in asks] == [
        "default", "anthropic/claude-haiku-5-5", "anthropic/claude-opus-5-5",
    ]
    assert harness(lines, "summary")[0].split()[6:9] == ["<Q3local>", "<Q3haiku>", "<Q3opus>"]


def test_the_smoke_test_runs_the_whole_chain_on_a_few_questions_once():
    lines = night("-Smoke")

    asks = harness(lines, "ask")
    assert len(asks) == 4
    assert all("--ids Q01,Q13,U01" in a and "--repetitions 1" in a for a in asks)
    for command in ("passages", "sentences-given", "quotes", "summary"):
        assert harness(lines, command)
    assert not any(line.startswith("uv run pytest") for line in lines)


def test_the_faithfulness_judge_runs_only_when_asked():
    lines = night("-Faithfulness", "-SkipLocalRepetitions", "-CloudModels", "anthropic/claude-opus-5-5")

    judged = [line for line in lines if " faithfulness " in line]
    assert len(judged) == 2 and all("--with ragas==0.4.4" in line for line in judged)
