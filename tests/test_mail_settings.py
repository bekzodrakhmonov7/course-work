"""The mail server the wiki sends through, set by a system administrator: host, port, TLS mode, user name, password,
timeout and sender address; today's values until set (GLOSSARY "Wiki-wide setting"). The password is kept encrypted with
the data keys and read back only as set or not (ADR-0026). A change holds from the next mail sent, and a test mail tells
whether the settings in force work. An installation refuses the TLS mode none, but for the mail catcher of a
demonstration (ADR-0029).

Over the HTTP API with a recording mailer.
"""

import os

import pytest

from course_work.config import get_settings
from course_work.data_keys import DataKeys
from course_work.re_encrypt import ReEncrypted, missing_keys, re_encrypt
from course_work.services.storage import FileStorage
from tests.accounts import sessions_as
from tests.api import add_first_system_administrator, add_user, auth_header, login, security_events
from tests.data_keys import key_line

MAIL = "/admin/mail"
TEST_MAIL = "/admin/mail/test-mail"

DEFAULTS = {
    "host": "127.0.0.1",
    "port": 1025,
    "tls": "none",
    "username": None,
    "password_set": False,
    "timeout_seconds": 10,
    "sender": "Wiki <wiki@localhost>",
}
SETTINGS = {key: value for key, value in DEFAULTS.items() if key != "password_set"}


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


async def _set(client, headers, **changes):
    return await client.put(MAIL, json={**SETTINGS, **changes}, headers=headers)


async def test_the_settings_are_todays_until_set_and_only_a_system_administrator_reads_and_sets_them(client):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))
    wanted = {
        "host": "mail.example.com",
        "port": 587,
        "tls": "starttls",
        "username": "wiki",
        "timeout_seconds": 30,
        "sender": "Onboarding <onboarding@example.com>",
    }

    assert (await client.get(MAIL, headers=root)).json() == DEFAULTS
    assert (await client.get(MAIL, headers=boris)).status_code == 403
    assert (await _set(client, boris, **wanted)).status_code == 403
    assert (await client.put(MAIL, json=SETTINGS)).status_code == 401

    changed = await _set(client, root, **wanted)

    assert (changed.status_code, changed.json()) == (200, {**wanted, "password_set": False})
    assert (await client.get(MAIL, headers=root)).json() == {**wanted, "password_set": False}


@pytest.mark.parametrize(
    "changes, sentence",
    [
        ({"host": ""}, "The mail server's host must be from 1 to 253 characters."),
        ({"host": "m" * 254}, "The mail server's host must be from 1 to 253 characters."),
        ({"port": 0}, "The mail server's port must be a whole number from 1 to 65535."),
        ({"port": 65536}, "The mail server's port must be a whole number from 1 to 65535."),
        ({"timeout_seconds": 0}, "The seconds the mail server is waited for must be a whole number from 1 to 300."),
        ({"timeout_seconds": 301}, "The seconds the mail server is waited for must be a whole number from 1 to 300."),
        ({"tls": "ssl"}, "The TLS mode must be one of none, starttls or tls."),
        ({"username": ""}, "The user name must be from 1 to 254 characters, or none."),
        ({"sender": "wiki"}, "The sender address must be an email address, as in Wiki <wiki@example.com>."),
        ({"sender": ""}, "The sender address must be an email address, as in Wiki <wiki@example.com>."),
        ({"password": ""}, "The password must be from 1 to 500 characters; clear it to send without one."),
    ],
)
async def test_a_value_out_of_bounds_is_refused_naming_its_bounds(client, changes, sentence):
    root = await _root(client)

    refused = await _set(client, root, **changes)

    assert (refused.status_code, refused.json()["detail"][0]["msg"]) == (422, sentence)
    assert (await client.get(MAIL, headers=root)).json() == DEFAULTS


async def test_the_password_is_never_given_back_only_whether_it_is_set_and_it_can_be_cleared(client):
    root = await _root(client)

    set_ = await _set(client, root, password="hunter22")

    assert set_.json() == {**DEFAULTS, "password_set": True}
    assert "hunter22" not in set_.text
    assert "hunter22" not in (await client.get(MAIL, headers=root)).text
    # A change that does not give the password keeps it.
    assert (await _set(client, root, port=2525)).json()["password_set"] is True
    assert (await _set(client, root, port=2525, password=None)).json()["password_set"] is False
    assert (await client.get(MAIL, headers=root)).json() == {**DEFAULTS, "port": 2525}


async def test_a_change_is_a_security_event_naming_the_old_and_new_values_and_never_the_password(client):
    root = await _root(client)

    await _set(client, root, host="mail.example.com", tls="tls", username="wiki", password="hunter22")
    await _set(client, root, host="mail.example.com", tls="tls", username="wiki", sender="Wiki <wiki@example.com>")

    second, first = await security_events(client, type="mail_settings_set")
    assert (first["actor"]["email"], first["details"]) == (
        "root@example.com",
        {
            "host_before": "127.0.0.1",
            "host_after": "mail.example.com",
            "tls_before": "none",
            "tls_after": "tls",
            "username_before": None,
            "username_after": "wiki",
            "password_before": "not set",
            "password_after": "set",
        },
    )
    assert second["details"] == {"sender_before": "Wiki <wiki@localhost>", "sender_after": "Wiki <wiki@example.com>"}
    assert "hunter22" not in str(first)


async def test_the_next_invitation_is_sent_from_the_new_sender_through_the_new_server(client, mailer):
    root = await _root(client)
    await client.post("/invitations", json={"email": "before@example.com"}, headers=root)

    await _set(client, root, host="mail.example.com", port=465, tls="tls", username="wiki", password="hunter22",
               sender="Onboarding <onboarding@example.com>")
    await client.post("/invitations", json={"email": "after@example.com"}, headers=root)

    before, after = mailer.servers
    assert (before.sender, before.host) == ("Wiki <wiki@localhost>", "127.0.0.1")
    assert [email.to for email in mailer.sent] == ["before@example.com", "after@example.com"]
    assert (after.sender, after.host, after.port, after.tls.value, after.username, after.password) == (
        "Onboarding <onboarding@example.com>", "mail.example.com", 465, "tls", "wiki", "hunter22"
    )


async def test_a_test_mail_goes_to_the_administrators_own_address_with_the_settings_in_force(client, mailer):
    root = await _root(client)
    await _set(client, root, sender="Onboarding <onboarding@example.com>")

    sent = await client.post(TEST_MAIL, headers=root)

    assert (sent.status_code, sent.json()) == (200, {"sent": True, "error": None})
    [email] = mailer.sent
    assert email.to == "root@example.com"
    assert mailer.servers[-1].sender == "Onboarding <onboarding@example.com>"
    [event] = await security_events(client, type="test_mail_sent")
    assert (event["actor"]["email"], event["outcome"], event["details"]) == ("root@example.com", "success", {})


async def test_a_test_mail_the_server_does_not_take_answers_with_the_servers_error(client, mailer):
    root = await _root(client)
    mailer.fail = True

    sent = await client.post(TEST_MAIL, headers=root)

    assert (sent.status_code, sent.json()) == (200, {"sent": False, "error": "The mail server is unavailable"})
    [event] = await security_events(client, type="test_mail_sent")
    assert (event["outcome"], event["details"]) == ("failure", {"error": "The mail server is unavailable"})


async def test_only_a_system_administrator_sends_a_test_mail(client, mailer):
    await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))

    assert (await client.post(TEST_MAIL, headers=boris)).status_code == 403
    assert (await client.post(TEST_MAIL)).status_code == 401
    assert mailer.sent == []


async def test_the_re_encrypt_command_moves_the_password_to_the_newest_data_key(client, tmp_path):
    root = await _root(client)
    await _set(client, root, password="hunter22")
    key_2 = key_line(2)
    both = DataKeys.parse("\n".join([os.environ["WIKI_DATA_KEYS"], key_2]))
    newest_only = DataKeys.parse(key_2)
    api = sessions_as(client.sessions, "api")
    storage = FileStorage(tmp_path, both)

    assert await missing_keys(api, storage=storage, data_keys=newest_only) == [1]
    done = await re_encrypt(api, storage=storage, data_keys=both)

    assert done == ReEncrypted(
        key_number=2, attachment_files=0, authenticator_secrets=0, access_keys=0, setting_secrets=1, unused=[1]
    )
    assert await missing_keys(api, storage=storage, data_keys=newest_only) == []
    client.app.state.data_keys = newest_only
    await client.post(TEST_MAIL, headers=root)
    assert client.mailer.servers[-1].password == "hunter22"


IN_THE_CLEAR = "An installation sends no mail in the clear: set the TLS mode to starttls or tls."


@pytest.fixture
def run_as(monkeypatch):
    """Sets the wiki's environment as an installation's configuration would: `run_as("production")`, and with
    `mail_catcher=True` as the demonstration's file does."""

    def set_(environment: str, *, mail_catcher: bool = False) -> None:
        monkeypatch.setenv("WIKI_ENVIRONMENT", environment)
        monkeypatch.setenv("WIKI_MAIL_CATCHER", "true" if mail_catcher else "false")
        get_settings.cache_clear()

    yield set_
    monkeypatch.undo()
    get_settings.cache_clear()


async def test_an_installation_refuses_the_tls_mode_none_whatever_the_server_and_takes_the_other_two(client, run_as):
    root = await _root(client)
    run_as("production")

    for server in ({}, {"host": "mail.example.com", "port": 25}, {"host": "mailpit", "port": 1025}):
        refused = await _set(client, root, tls="none", **server)
        assert (refused.status_code, refused.json()["detail"]) == (422, IN_THE_CLEAR)
    assert (await client.get(MAIL, headers=root)).json() == DEFAULTS
    assert await security_events(client, type="mail_settings_set") == []

    for mode in ("starttls", "tls"):
        taken = await _set(client, root, host="mail.example.com", port=587, tls=mode)
        assert (taken.status_code, taken.json()["tls"]) == (200, mode)


async def test_the_demonstration_takes_the_tls_mode_none_for_its_mail_catcher_and_for_no_other_server(client, run_as):
    root = await _root(client)
    run_as("production", mail_catcher=True)

    for server in ({"host": "mail.example.com", "port": 1025}, {"host": "mailpit", "port": 25}, {}):
        refused = await _set(client, root, tls="none", **server)
        assert (refused.status_code, refused.json()["detail"]) == (422, IN_THE_CLEAR)

    taken = await _set(client, root, host="mailpit", port=1025, tls="none")

    assert (taken.status_code, taken.json()) == (200, {**DEFAULTS, "host": "mailpit", "port": 1025})
