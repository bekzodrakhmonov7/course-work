"""The disk check that `make up` runs on the host (SR-09): does Docker's data lie on an encrypted device?

The check asks Docker for its data directory, `findmnt` for the device that holds it and `lsblk` for that device
and the devices under it. Here each of the three is a script on PATH that answers as a host would, so the check's
decision is tested without a real disk; the check on a real server is a manual run. It needs a POSIX shell: where
none is found every test here is skipped, with that reason.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SHELL = shutil.which("sh")

pytestmark = pytest.mark.skipif(SHELL is None, reason="no POSIX shell (sh) to run the disk check with")


def _command(folder: Path, name: str, output: str, status: int = 0) -> None:
    path = folder / name
    path.write_text(f"#!/bin/sh\ncat <<'END'\n{output}\nEND\nexit {status}\n", encoding="utf-8", newline="\n")
    path.chmod(0o755)


def _check(tmp_path: Path, *, data: str, source: str = "", devices: str = "", lsblk_status: int = 0):
    """Runs the check on a host whose Docker keeps its data in `data`, mounted from `source`, whose device is of
    the kinds `devices` lists (the device first, then those under it)."""
    commands = tmp_path / "bin"
    commands.mkdir()
    _command(commands, "docker", data)
    _command(commands, "findmnt", source)
    _command(commands, "lsblk", devices, lsblk_status)
    return subprocess.run(
        [SHELL, "disk-check.sh"],
        cwd=ROOT,
        env={**os.environ, "PATH": f"{commands}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
    )


def test_docker_data_on_an_unencrypted_disk_is_warned_of_and_the_wiki_still_starts(tmp_path):
    checked = _check(tmp_path, data=str(tmp_path), source="/dev/sda2", devices="part\ndisk")

    assert checked.returncode == 0
    assert "not encrypted" in checked.stderr
    assert "could not check" not in checked.stdout + checked.stderr


def test_docker_data_on_an_encrypted_device_is_reported_encrypted(tmp_path):
    checked = _check(tmp_path, data=str(tmp_path), source="/dev/mapper/vg-root", devices="lvm\ncrypt\npart\ndisk")

    assert checked.returncode == 0
    assert "lies on an encrypted device" in checked.stdout
    assert checked.stderr == ""


def test_a_data_directory_the_host_cannot_see_is_not_checked_as_on_docker_desktop(tmp_path):
    # Docker Desktop keeps its data inside its own virtual machine: the directory Docker names is not on the host.
    checked = _check(tmp_path, data="/var/lib/docker-not-on-this-host", source="/dev/sda2", devices="crypt")

    assert checked.returncode == 0
    assert "could not check" in checked.stderr
    assert "lies on an encrypted device" not in checked.stdout


def test_a_host_that_gives_no_answer_is_not_checked(tmp_path):
    checked = _check(tmp_path, data=str(tmp_path), source="/dev/sda2", devices="", lsblk_status=1)

    assert checked.returncode == 0
    assert "could not check" in checked.stderr
    assert "lies on an encrypted device" not in checked.stdout


def test_a_docker_that_does_not_answer_is_not_checked(tmp_path):
    checked = _check(tmp_path, data="")

    assert checked.returncode == 0
    assert "could not check" in checked.stderr
