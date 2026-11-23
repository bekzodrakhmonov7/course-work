"""The command on the server that resets a user's authenticator, run against the wiki the HTTP tests use."""

import pytest
from sqlalchemy import select

from course_work import reset_authenticator as command
from course_work.models import User
from course_work.reset_authenticator import Refused, reset_authenticator
from tests.api import WikiClient, add_user, auth_header, security_events, session_token_in, signed_in
from tests.test_recovery_codes import add_user_with_recovery_codes
from tests.test_remembered_browsers import sign_in as sign_in_from_browser
from tests.test_two_step_sign_in import CODE_NEEDED, WRONG_CODE, begin_set_up, code_of, complete_set_up, sign_in
from tests.test_two_step_sign_in_requirement import (
    add_system_administrator_with_authenticator,
    me,
    require_of_everyone,
)


async def id_of(client: WikiClient, email: str) -> str:
    async with client.sessions() as session:
        return str(await session.scalar(select(User.id).where(User.email == email)))


async def run_command(client: WikiClient, email: str) -> str:
    return await reset_authenticator(client.sessions, email, mailer=client.mailer, wiki_name="Course Work Wiki")


async def test_the_command_resets_the_only_system_administrators_authenticator_and_the_password_alone_signs_in(
    client,
):
    await add_system_administrator_with_authenticator(client, "root@example.com")

    assert await run_command(client, "root@example.com") == "root@example.com"

    assert (await sign_in(client, "root@example.com")).status_code == 200


async def test_after_the_command_the_old_codes_recovery_codes_and_remembered_browser_token_all_fail(client):
    nina, old_secret, old_codes = await add_user_with_recovery_codes(client, "nina@example.com")
    token = (
        await sign_in_from_browser(client, "nina@example.com", code=code_of(client, old_secret), remember=True)
    ).json()["remembered_browser_token"]
    client.clock.pass_(seconds=30)

    await run_command(client, "nina@example.com")

    # The session that was open keeps working, and sets up an authenticator again: what are the old ones worth then?
    new_secret = (await begin_set_up(client, nina)).json()["secret"]
    assert (await complete_set_up(client, nina, code_of(client, new_secret))).status_code == 200
    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com", code=code_of(client, old_secret))).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=old_codes[0])).json() == WRONG_CODE
    assert (await sign_in_from_browser(client, "nina@example.com", browser=token)).json() == CODE_NEEDED


async def test_while_two_step_sign_in_is_required_the_command_takes_the_user_to_set_up_at_the_next_sign_in(client):
    await require_of_everyone(client)

    await run_command(client, "root@example.com")

    response = await sign_in(client, "root@example.com")
    assert response.status_code == 200, response.text
    assert (await me(client, auth_header(session_token_in(response))))["set_up_due"] is True


async def test_the_address_is_matched_without_regard_to_letter_case(client):
    await add_user_with_recovery_codes(client, "nina@example.com")

    assert await run_command(client, " Nina@Example.COM ") == "nina@example.com"

    assert (await sign_in(client, "nina@example.com")).status_code == 200


async def test_the_user_is_emailed_as_after_a_system_administrators_reset_and_it_is_recorded(client, mailer):
    await add_user_with_recovery_codes(client, "nina@example.com")
    mailer.sent.clear()

    await run_command(client, "nina@example.com")

    [email] = mailer.sent
    assert email.to == "nina@example.com"
    assert email.subject == "A system administrator reset the authenticator of your account at Course Work Wiki"
    assert "The authenticator and the recovery codes you had no longer work." in email.text
    [reset] = await security_events(client, type="authenticator_reset")
    assert (reset["actor"], reset["object_id"], reset["details"], reset["source_address"]) == (
        None,
        await id_of(client, "nina@example.com"),
        {"by_command": True},
        None,
    )


async def test_an_unknown_address_is_refused_and_nothing_changes(client, mailer):
    _, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    mailer.sent.clear()

    with pytest.raises(Refused, match="No user has the email address nobody@example.com"):
        await run_command(client, "nobody@example.com")

    assert mailer.sent == []
    assert await security_events(client, type="authenticator_reset") == []
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_a_user_without_an_authenticator_is_refused_and_a_pending_set_up_stays_pending(client, mailer):
    omar = await signed_in(client, await add_user(client, "omar@example.com"))
    secret = (await begin_set_up(client, omar)).json()["secret"]

    with pytest.raises(Refused, match="omar@example.com has no authenticator set up"):
        await run_command(client, "omar@example.com")

    assert mailer.sent == []
    assert await security_events(client, type="authenticator_reset") == []
    assert (await complete_set_up(client, omar, code_of(client, secret))).status_code == 200


def test_in_the_terminal_the_command_says_what_it_reset_and_ends_with_success(monkeypatch, capsys):
    async def reset(email: str) -> str:
        return email.lower()

    monkeypatch.setattr(command, "_run", reset)

    assert command.main(["Nina@example.com"]) == 0

    assert "Reset the authenticator of nina@example.com" in capsys.readouterr().out


def test_in_the_terminal_a_refusal_is_reported_and_ends_with_a_failure_status(monkeypatch, capsys):
    async def refuse(email: str) -> str:
        raise Refused(f"No user has the email address {email}")

    monkeypatch.setattr(command, "_run", refuse)

    assert command.main(["nobody@example.com"]) == 1

    said = capsys.readouterr()
    assert said.out == ""
    assert said.err == "Nothing was changed: No user has the email address nobody@example.com.\n"


def test_the_command_needs_the_address(capsys):
    with pytest.raises(SystemExit) as exit_:
        command.main([])

    assert exit_.value.code == 2
