"""The operator adds a data key (ADR-0026): `make data-key` appends one with the next number to the data-keys file, and
the api, restarted, records the security event "data key added" once, as the operator's. The worker never records it.

`make data-key` runs data-key.sh on the host; it needs a POSIX shell, and where none is found its tests are skipped.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from course_work.data_keys import DataKeys
from course_work.main import create_app
from tests.accounts import sessions_as
from tests.api import WikiClient, security_events
from tests.data_keys import key_line

ROOT = Path(__file__).resolve().parent.parent
SHELL = shutil.which("sh")
needs_a_shell = pytest.mark.skipif(SHELL is None, reason="no POSIX shell (sh) to run data-key.sh with")


async def _api_starts_with(client: WikiClient, keys: str) -> None:
    """The api started, and stopped again, with a data-keys file of `keys`."""
    app = create_app()
    app.state.sessions = sessions_as(client.sessions, "api")
    app.state.model_giver = client.providers.model_giver
    app.state.now = client.clock
    app.state.data_keys = DataKeys.parse(keys)
    async with app.router.lifespan_context(app):
        pass


async def test_the_api_records_a_newer_data_key_once_as_the_operators(client):
    keys = f"{os.environ['WIKI_DATA_KEYS']}\n{key_line(2)}"

    await _api_starts_with(client, keys)
    await _api_starts_with(client, keys)

    [event] = await security_events(client, type="data_key_added")
    assert (event["actor"], event["actor_email"], event["by_operator"]) == (None, None, True)
    assert event["details"] == {"key_number": 2}


async def test_a_key_no_newer_than_one_recorded_is_not_recorded_again(client):
    key_1 = os.environ["WIKI_DATA_KEYS"]
    await _api_starts_with(client, f"{key_1}\n{key_line(2)}")

    # The operator deleted key 2 again, and put back a key 1 alone: nothing newer.
    await _api_starts_with(client, key_1)
    await _api_starts_with(client, f"{key_1}\n{key_line(3)}")

    assert [event["details"] for event in await security_events(client, type="data_key_added")] == [
        {"key_number": 3},
        {"key_number": 2},
    ]


def _add_a_key(keys_file: Path) -> subprocess.CompletedProcess:
    return subprocess.run([SHELL, "data-key.sh", str(keys_file)], cwd=ROOT, capture_output=True, text=True)


@needs_a_shell
def test_make_data_key_appends_a_key_with_the_next_number_and_changes_no_line_there(tmp_path):
    keys_file = tmp_path / "data_keys"
    before = f"1 {key_line(1).split()[1]}\n3 {key_line(3).split()[1]}\n"
    keys_file.write_bytes(before.encode())

    added = _add_a_key(keys_file)

    assert added.returncode == 0, added.stderr
    after = keys_file.read_bytes().decode()
    assert after.startswith(before)
    [new_line] = after[len(before) :].splitlines()
    assert new_line.split()[0] == "4"
    # A key the wiki reads, fresh: none of those before.
    keys = DataKeys.parse(after)
    assert (keys.newest, keys.numbers) == (4, [1, 3, 4])
    assert new_line.split()[1] not in before
    assert "4" in added.stdout
    assert new_line.split()[1] not in added.stdout


@needs_a_shell
def test_make_data_key_appends_on_a_line_of_its_own_to_a_file_without_a_last_newline(tmp_path):
    keys_file = tmp_path / "data_keys"
    keys_file.write_bytes(key_line(1).encode())

    assert _add_a_key(keys_file).returncode == 0

    assert DataKeys.parse(keys_file.read_text()).numbers == [1, 2]


@needs_a_shell
def test_make_data_key_adds_to_the_file_make_secrets_left_readable_only_and_leaves_it_so(tmp_path):
    keys_file = tmp_path / "data_keys"
    keys_file.write_text(f"{key_line(1)}\n")
    keys_file.chmod(0o444)

    added = _add_a_key(keys_file)

    assert added.returncode == 0, added.stderr
    assert DataKeys.parse(keys_file.read_text()).numbers == [1, 2]
    assert not os.access(keys_file, os.W_OK)


@needs_a_shell
def test_make_data_key_refuses_without_a_data_keys_file_and_writes_none(tmp_path):
    keys_file = tmp_path / "data_keys"

    added = _add_a_key(keys_file)

    assert added.returncode != 0
    assert "make secrets" in added.stderr
    assert not keys_file.exists()
