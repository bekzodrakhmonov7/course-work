"""The command on the server that re-encrypts the stored data to the newest data key (ADR-0026), run against the wiki
the HTTP tests use and attachment files in a temporary folder.

The operator adds a data key (`make data-key`), restarts the wiki and runs the command; afterwards every attachment
file and every authenticator secret is read with the newest key alone, and the older keys may be deleted.
"""

import os

import pytest

from course_work import re_encrypt as command
from course_work.data_keys import DataKeys
from course_work.re_encrypt import ReEncrypted, Refused, re_encrypt
from course_work.services.storage import FileStorage
from tests.accounts import sessions_as
from tests.api import WikiClient, security_events
from tests.data_keys import key_line
from tests.two_step import add_user_with_recovery_codes, begin_moving_authenticator, code_of, complete_set_up, sign_in

FILES = {"hub/page/one": b"the first file", "hub/page/two": b"the second file"}
# The data key the operator adds, numbered 2.
KEY_2 = key_line(2)


def _key_1() -> str:
    """The data keys the tests' wiki starts with: key 1 alone."""
    return os.environ["WIKI_DATA_KEYS"]


async def _stored_under_key_1(client: WikiClient, tmp_path) -> str:
    """Two attachment files and an authenticator, written under key 1: the authenticator's secret."""
    storage = FileStorage(tmp_path, DataKeys.parse(_key_1()))
    for path, content in FILES.items():
        await storage.upload_file(path, content)
    _, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    return secret


def _restarted_with(client: WikiClient, *lines: str) -> DataKeys:
    """The wiki restarted with a data-keys file of these lines."""
    client.app.state.data_keys = DataKeys.parse("\n".join(lines))
    return client.app.state.data_keys


async def _run(client: WikiClient, tmp_path, keys: DataKeys) -> ReEncrypted:
    # As in the api's container: under the api's database account.
    return await re_encrypt(sessions_as(client.sessions, "api"), storage=FileStorage(tmp_path, keys), data_keys=keys)


async def _everything_is_read(client: WikiClient, tmp_path, keys: DataKeys, secret: str) -> None:
    storage = FileStorage(tmp_path, keys)
    assert {path: await storage.download_file(path) for path in FILES} == FILES
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_after_the_command_everything_is_read_with_only_the_newest_key_and_the_older_one_is_named_unused(
    client, tmp_path
):
    secret = await _stored_under_key_1(client, tmp_path)
    both = _restarted_with(client, _key_1(), KEY_2)

    done = await _run(client, tmp_path, both)

    assert done == ReEncrypted(key_number=2, attachment_files=2, authenticator_secrets=1, unused=[1])
    await _everything_is_read(client, tmp_path, _restarted_with(client, KEY_2), secret)


async def test_a_second_run_changes_nothing_and_still_names_the_unused_key(client, tmp_path):
    secret = await _stored_under_key_1(client, tmp_path)
    both = _restarted_with(client, _key_1(), KEY_2)
    await _run(client, tmp_path, both)
    files = {path: (tmp_path / path).read_bytes() for path in FILES}

    again = await _run(client, tmp_path, both)

    assert again == ReEncrypted(key_number=2, attachment_files=0, authenticator_secrets=0, unused=[1])
    assert {path: (tmp_path / path).read_bytes() for path in FILES} == files
    await _everything_is_read(client, tmp_path, _restarted_with(client, KEY_2), secret)


async def test_a_pending_move_of_an_authenticator_is_re_encrypted_too(client, tmp_path):
    header, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    new_secret = (await begin_moving_authenticator(client, header, code_of(client, secret))).json()["secret"]
    client.clock.pass_(seconds=30)

    done = await _run(client, tmp_path, _restarted_with(client, _key_1(), KEY_2))

    assert done.authenticator_secrets == 2
    _restarted_with(client, KEY_2)
    assert (await complete_set_up(client, header, code_of(client, new_secret))).status_code == 200


async def test_the_run_is_recorded_as_the_operators_with_the_key_number_and_the_counts(client, tmp_path):
    await _stored_under_key_1(client, tmp_path)

    await _run(client, tmp_path, _restarted_with(client, _key_1(), KEY_2))

    [event] = await security_events(client, type="stored_data_re_encrypted")
    assert event["actor"] is None
    assert event["actor_email"] is None
    assert event["by_operator"] is True
    assert event["details"] == {"key_number": 2, "attachment_files": 2, "authenticator_secrets": 1}


async def test_an_item_under_a_key_no_longer_in_the_file_stops_the_command_naming_the_key_and_records_nothing(
    client, tmp_path
):
    await _stored_under_key_1(client, tmp_path)

    with pytest.raises(Refused, match="data key 1, which the data-keys file does not hold"):
        await _run(client, tmp_path, _restarted_with(client, KEY_2))

    assert await security_events(client, type="stored_data_re_encrypted") == []


async def test_a_file_not_encrypted_by_the_wiki_stops_the_command_naming_the_file(client, tmp_path):
    (tmp_path / "placed").mkdir()
    (tmp_path / "placed" / "by-hand").write_bytes(b"put there by hand")

    with pytest.raises(Refused, match="placed/by-hand"):
        await _run(client, tmp_path, _restarted_with(client, _key_1(), KEY_2))


def test_in_the_terminal_the_command_says_what_it_did_and_ends_with_success(monkeypatch, capsys):
    async def done() -> ReEncrypted:
        return ReEncrypted(key_number=3, attachment_files=5, authenticator_secrets=2, unused=[1, 2])

    monkeypatch.setattr(command, "_run", done)

    assert command.main([]) == 0

    said = capsys.readouterr().out
    assert "Re-encrypted to data key 3: 5 attachment files and 2 authenticator secrets." in said
    assert "Nothing uses data keys 1, 2 any more" in said


def test_in_the_terminal_a_refusal_is_reported_and_ends_with_a_failure_status(monkeypatch, capsys):
    async def refuse() -> ReEncrypted:
        raise Refused("The attachment file a/b: the data was encrypted with data key 1, which is gone")

    monkeypatch.setattr(command, "_run", refuse)

    assert command.main([]) == 1

    said = capsys.readouterr()
    assert said.out == ""
    assert said.err.startswith("Stopped: The attachment file a/b: the data was encrypted with data key 1")
