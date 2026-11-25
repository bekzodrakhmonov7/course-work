"""The dry run prints the plan of the committed fixture and touches no installation and no run folder."""

import re

from evaluation.harness.__main__ import main


def test_the_dry_run_prints_the_plan_and_makes_no_run_folder(tmp_path, capsys):
    assert main(["load", "--dry-run", "--runs", str(tmp_path)]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["1", "sign_in", "admin", "by", "admin"]
    assert lines[-2].split() == [str(len(lines) - 1), "state_check", "fixture"]
    assert any(line.split()[1:] == ["save_page", "P3-05", "v3", "by", "h3-editor-b"] for line in lines)
    assert list(tmp_path.iterdir()) == []


def test_the_dry_run_with_the_injection_layer_ends_with_its_state_check(capsys):
    assert main(["load", "--dry-run", "--with-injection-layer"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[-2].split()[1:] == ["state_check", "fixture", "and", "injection", "layer"]
    assert sum(1 for line in lines if re.fullmatch(r"I\d\d", line.split()[2:3][0] if line.split()[2:3] else "")) == 25
