"""A user moves their authenticator to another device, or turns it off, proving the password and a current code.

Over the HTTP API, as tests/test_two_step_sign_in.py, whose helpers these tests use.
"""

from sqlalchemy import text

from tests.api import LOCKED_OUT, PASSWORD, WRONG_PASSWORD, WikiClient, add_user, from_elsewhere, security_events, signed_in
from tests.test_recovery_codes import add_user_with_recovery_codes
from tests.test_two_step_sign_in import (
    CODE_NEEDED,
    WRONG_CODE,
    a_wrong_code,
    begin_set_up,
    code_of,
    complete_set_up,
    sign_in,
)

WRONG_CURRENT_PASSWORD = {"detail": "The current password is not correct", "code": "wrong_current_password"}
NO_AUTHENTICATOR = {"detail": "No authenticator is set up.", "code": "no_authenticator"}


# The security event of setting up the authenticator a test moves or turns off.
SET_UP = [("authenticator_set_up", "nina@example.com")]


async def _authenticator_events(client: WikiClient) -> list[tuple[str, str]]:
    """The security events of authenticators, newest first: the type and whose."""
    return [
        (event["type"], event["actor"]["email"])
        for event in await security_events(client)
        if event["type"].startswith("authenticator_")
    ]


async def begin_move(client: WikiClient, header: dict, code: str, password: str = PASSWORD):
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/authenticator/move", json={"password": password, "code": code}, headers=header)


async def turn_off(client: WikiClient, header: dict, code: str, password: str = PASSWORD):
    async with from_elsewhere(client) as someone:
        return await someone.post(
            "/auth/authenticator/turn-off", json={"password": password, "code": code}, headers=header
        )


async def move(client: WikiClient, header: dict, old_secret: str) -> tuple[str, list[str]]:
    """Move the user's authenticator: the new secret and the new recovery codes. The clock then moves one step on."""
    new_secret = (await begin_move(client, header, code_of(client, old_secret))).json()["secret"]
    completed = await complete_set_up(client, header, code_of(client, new_secret))
    assert completed.status_code == 200, completed.text
    client.clock.pass_(seconds=30)
    return new_secret, completed.json()["recovery_codes"]


# Moving


async def test_beginning_a_move_answers_with_a_new_secret_and_until_its_first_code_the_old_authenticator_signs_in(
    client, mailer
):
    header, old_secret, old_codes = await add_user_with_recovery_codes(client, "nina@example.com")
    mailer.sent.clear()

    response = await begin_move(client, header, code_of(client, old_secret))

    assert response.status_code == 200, response.text
    new_secret = response.json()["secret"]
    assert len(new_secret) == 32 and new_secret != old_secret
    assert f"secret={new_secret}" in response.json()["otpauth_uri"]
    assert mailer.sent == []
    assert (await client.get("/auth/me", headers=header)).json()["has_authenticator"] is True

    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com", code=code_of(client, new_secret))).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=code_of(client, old_secret))).status_code == 200
    assert (await sign_in(client, "nina@example.com", code=old_codes[0])).status_code == 200

    async with client.sessions() as session:
        [row] = (await session.execute(text("SELECT * FROM authenticators"))).all()
    assert all(new_secret not in str(value) for value in row)


async def test_after_the_first_code_from_the_new_device_it_signs_in_and_the_old_one_and_the_old_recovery_codes_do_not(
    client,
):
    header, old_secret, old_codes = await add_user_with_recovery_codes(client, "nina@example.com")
    new_secret = (await begin_move(client, header, code_of(client, old_secret))).json()["secret"]
    first_code = code_of(client, new_secret)

    completed = await complete_set_up(client, header, first_code)

    assert completed.status_code == 200, completed.text
    new_codes = completed.json()["recovery_codes"]
    assert len(set(new_codes)) == 10
    assert not set(new_codes) & set(old_codes)
    # The session that was open keeps working.
    assert (await client.get("/auth/me", headers=header)).json()["has_authenticator"] is True
    # The first code is spent, as that of set-up is.
    assert (await sign_in(client, "nina@example.com", code=first_code)).json() == WRONG_CODE

    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", code=code_of(client, old_secret))).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=old_codes[0])).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=code_of(client, new_secret))).status_code == 200
    assert (await sign_in(client, "nina@example.com", code=new_codes[0])).json()["recovery_codes_left"] == 9
    # The move is over: a code confirms nothing more.
    client.clock.pass_(seconds=30)
    assert (await complete_set_up(client, header, code_of(client, new_secret))).status_code == 409


async def test_beginning_a_move_is_refused_on_a_wrong_password_or_code_and_each_counts_as_a_failed_sign_in(client):
    header, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")

    for _ in range(2):
        refused = await begin_move(client, header, code_of(client, secret), WRONG_PASSWORD)
        assert refused.status_code == 400, refused.text
        assert refused.json() == WRONG_CURRENT_PASSWORD
    for _ in range(3):
        refused = await begin_move(client, header, a_wrong_code(client, secret))
        # Not 401: that status means the session has ended, and this session is fine.
        assert refused.status_code == 400, refused.text
        assert refused.json() == WRONG_CODE

    # Five failures: the address is closed, and so are moving and turning off.
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).json() == LOCKED_OUT
    for refuse in (begin_move, turn_off):
        during_the_lockout = await refuse(client, header, code_of(client, secret))
        assert during_the_lockout.status_code == 429
        assert during_the_lockout.json() == LOCKED_OUT

    # Nothing was moved or turned off on the way.
    client.clock.pass_(minutes=16)
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_a_wrong_first_code_from_the_new_device_moves_nothing_and_counts_as_a_failed_sign_in(client):
    header, old_secret, old_codes = await add_user_with_recovery_codes(client, "nina@example.com")
    new_secret = (await begin_move(client, header, code_of(client, old_secret))).json()["secret"]

    for _ in range(4):
        # The old device's code is not the new one's.
        refused = await complete_set_up(client, header, code_of(client, old_secret, steps_ago=-1))
        assert refused.status_code == 400, refused.text
        assert refused.json() == WRONG_CODE

    # The fifth failure closes the address.
    assert (await sign_in(client, "nina@example.com", WRONG_PASSWORD)).status_code == 401
    assert (await complete_set_up(client, header, code_of(client, new_secret))).json() == LOCKED_OUT
    client.clock.pass_(minutes=16)
    assert (await sign_in(client, "nina@example.com", code=code_of(client, old_secret))).status_code == 200
    assert (await sign_in(client, "nina@example.com", code=old_codes[0])).status_code == 200


async def test_the_user_is_emailed_that_the_authenticator_was_moved_and_it_is_recorded(client, mailer):
    header, old_secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    mailer.sent.clear()

    new_secret, new_codes = await move(client, header, old_secret)

    [email] = mailer.sent
    assert email.to == "nina@example.com"
    assert email.subject == "Your authenticator at Course Work Wiki was moved to another device"
    assert "Your authenticator at Course Work Wiki was moved to another device" in email.text
    assert "If this was not you, tell a system administrator." in email.text
    assert "If this was not you, tell a system administrator." in email.html
    assert all(secret not in email.text + email.html for secret in (new_secret, *new_codes))
    assert await _authenticator_events(client) == [("authenticator_moved", "nina@example.com")] + SET_UP


async def test_an_authenticator_can_be_moved_again(client):
    header, first, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    second, _ = await move(client, header, first)

    third, _ = await move(client, header, second)

    assert (await sign_in(client, "nina@example.com", code=code_of(client, second))).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=code_of(client, third))).status_code == 200


# Turning off


async def test_turning_off_takes_the_password_and_a_code_and_then_the_password_alone_signs_in(client):
    header, secret, old_codes = await add_user_with_recovery_codes(client, "nina@example.com")

    response = await turn_off(client, header, code_of(client, secret))

    assert response.status_code == 204, response.text
    me = await client.get("/auth/me", headers=header)
    # The session that was open keeps working.
    assert me.json()["has_authenticator"] is False
    assert (await sign_in(client, "nina@example.com")).status_code == 200

    # The recovery codes went with it: an authenticator set up afterwards does not bring them back.
    new_secret = (await begin_set_up(client, header)).json()["secret"]
    assert (await complete_set_up(client, header, code_of(client, new_secret))).status_code == 200
    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com", code=old_codes[0])).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=code_of(client, new_secret))).status_code == 200


async def test_turning_off_is_refused_on_a_wrong_password_or_code_and_each_counts_as_a_failed_sign_in(client):
    header, secret, old_codes = await add_user_with_recovery_codes(client, "nina@example.com")

    for _ in range(2):
        refused = await turn_off(client, header, code_of(client, secret), WRONG_PASSWORD)
        assert refused.status_code == 400, refused.text
        assert refused.json() == WRONG_CURRENT_PASSWORD
    # A recovery code is not a code from the authenticator.
    for wrong in (a_wrong_code(client, secret), old_codes[0], old_codes[0]):
        refused = await turn_off(client, header, wrong)
        assert refused.status_code == 400, refused.text
        assert refused.json() == WRONG_CODE

    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).json() == LOCKED_OUT
    # Nothing was turned off on the way.
    client.clock.pass_(minutes=16)
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", code=old_codes[0])).status_code == 200


async def test_turning_off_during_a_move_leaves_no_authenticator(client):
    header, old_secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    new_secret = (await begin_move(client, header, code_of(client, old_secret))).json()["secret"]
    client.clock.pass_(seconds=30)

    assert (await turn_off(client, header, code_of(client, old_secret))).status_code == 204

    assert (await complete_set_up(client, header, code_of(client, new_secret))).status_code == 409
    assert (await sign_in(client, "nina@example.com")).status_code == 200


async def test_the_user_is_emailed_that_the_authenticator_was_turned_off_and_it_is_recorded(client, mailer):
    header, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    mailer.sent.clear()

    await turn_off(client, header, code_of(client, secret))

    [email] = mailer.sent
    assert email.to == "nina@example.com"
    assert email.subject == "The authenticator of your account at Course Work Wiki was turned off"
    assert "From now on, signing in asks for your password only." in email.text
    assert "If this was not you, tell a system administrator." in email.text
    assert "If this was not you, tell a system administrator." in email.html
    assert await _authenticator_events(client) == [("authenticator_turned_off", "nina@example.com")] + SET_UP


async def test_moving_and_turning_off_need_a_session_and_an_authenticator(client):
    header = await signed_in(client, await add_user(client, "omar@example.com"))
    # A set-up that is pending is not an authenticator.
    await begin_set_up(client, header)

    for path in ("/auth/authenticator/move", "/auth/authenticator/turn-off"):
        without_a_session = await client.post(path, json={"password": PASSWORD, "code": "123456"})
        assert without_a_session.status_code == 401
        async with from_elsewhere(client) as someone:
            without_an_authenticator = await someone.post(
                path, json={"password": PASSWORD, "code": "123456"}, headers=header
            )
        assert without_an_authenticator.status_code == 409, without_an_authenticator.text
        assert without_an_authenticator.json() == NO_AUTHENTICATOR
