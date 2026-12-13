"""A user sets up an authenticator, and from then on signs in with the password and a code (ADR-0010).

Over the HTTP API, with a clock the test moves. A code is worked out from the
secret the set-up answer returned and that clock. Every sign-in comes from a
client address of its own, because one client address may sign in only five
times a minute.
"""

import asyncio
import os
from urllib.parse import parse_qs, unquote, urlsplit

from sqlalchemy import text

from course_work.data_keys import DataKeys

from tests.api import (
    LOCKED_OUT,
    PASSWORD,
    WRONG_PASSWORD,
    WikiClient,
    add_user,
    auth_header,
    security_events,
    session_cookie_in,
    session_token_in,
    signed_in,
)
from tests.data_keys import key_line, with_a_newer_key
from tests.two_step import (
    CODE_NEEDED,
    WRONG_CODE,
    a_wrong_code,
    begin_set_up,
    code_of,
    complete_set_up,
    sign_in,
)


async def add_user_with_authenticator(client: WikiClient, email: str) -> str:
    """Store a user and set up their authenticator over HTTP; its secret. The clock then moves one step on."""
    header = await signed_in(client, await add_user(client, email))
    secret = (await begin_set_up(client, header)).json()["secret"]
    assert (await complete_set_up(client, header, code_of(client, secret))).status_code == 200
    # The first code is spent; the next step has a fresh one.
    client.clock.pass_(seconds=30)
    return secret


# Setting up


async def test_beginning_set_up_answers_with_the_secret_and_an_address_naming_the_wiki_and_the_user(client):
    header = await signed_in(client, await add_user(client, "nina@example.com"))

    response = await begin_set_up(client, header)

    assert response.status_code == 200, response.text
    secret = response.json()["secret"]
    # 160 bits in base32.
    assert len(secret) == 32
    address = urlsplit(response.json()["otpauth_uri"])
    assert (address.scheme, address.netloc) == ("otpauth", "totp")
    assert unquote(address.path) == "/Wiki:nina@example.com"
    assert parse_qs(address.query) == {"secret": [secret], "issuer": ["Wiki"]}


async def test_beginning_set_up_needs_the_right_password_and_a_wrong_one_counts_as_a_failed_sign_in(client):
    header = await signed_in(client, await add_user(client, "nina@example.com"))

    for _ in range(5):
        refused = await begin_set_up(client, header, WRONG_PASSWORD)
        assert refused.status_code == 400, refused.text
        assert refused.json() == {"detail": "The current password is not correct", "code": "wrong_current_password"}

    assert (await sign_in(client, "nina@example.com")).json() == LOCKED_OUT
    # During the lockout set-up is refused, whatever the password.
    with_the_right_password = await begin_set_up(client, header)
    assert with_the_right_password.status_code == 429
    assert with_the_right_password.json() == LOCKED_OUT


async def test_set_up_needs_a_session(client):
    assert (await client.post("/auth/authenticator/set-up", json={"password": PASSWORD})).status_code == 401
    assert (await client.post("/auth/authenticator/confirm", json={"code": "123456"})).status_code == 401


async def test_before_a_first_code_is_entered_sign_in_is_still_the_password_alone(client):
    header = await signed_in(client, await add_user(client, "nina@example.com"))
    assert (await begin_set_up(client, header)).status_code == 200

    response = await sign_in(client, "nina@example.com")

    assert response.status_code == 200, response.text
    assert (await client.get("/auth/me", headers=header)).json()["has_authenticator"] is False


async def test_a_wrong_first_code_confirms_nothing_and_a_right_one_does(client, mailer):
    header = await signed_in(client, await add_user(client, "nina@example.com"))
    secret = (await begin_set_up(client, header)).json()["secret"]

    refused = await complete_set_up(client, header, a_wrong_code(client, secret))

    # Not 401: that status means the session has ended, and this session is fine.
    assert refused.status_code == 400, refused.text
    assert refused.json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com")).status_code == 200
    assert mailer.sent == []

    confirmed = await complete_set_up(client, header, code_of(client, secret))

    assert confirmed.status_code == 200, confirmed.text
    me = await client.get("/auth/me", headers=header)
    # The session that was open keeps working.
    assert me.status_code == 200
    assert me.json()["has_authenticator"] is True
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED


async def test_the_user_is_emailed_that_an_authenticator_was_set_up_and_it_is_recorded(client, mailer):
    header = await signed_in(client, await add_user(client, "nina@example.com"))
    secret = (await begin_set_up(client, header)).json()["secret"]

    await complete_set_up(client, header, code_of(client, secret))

    [email] = mailer.sent
    assert email.to == "nina@example.com"
    assert email.subject == "An authenticator was set up for your account at Wiki"
    assert "An authenticator was set up for your account at Wiki" in email.text
    assert "If this was not you, tell a system administrator." in email.text
    assert "If this was not you, tell a system administrator." in email.html
    # A notice: it carries no link and no secret.
    assert "http" not in email.text and "href" not in email.html
    assert secret not in email.text and secret not in email.html
    [set_up] = await security_events(client, type="authenticator_set_up")
    assert (set_up["actor"]["email"], set_up["object_type"]) == ("nina@example.com", "user")


async def test_beginning_again_replaces_the_pending_set_up(client):
    header = await signed_in(client, await add_user(client, "nina@example.com"))
    first = (await begin_set_up(client, header)).json()["secret"]
    second = (await begin_set_up(client, header)).json()["secret"]
    assert first != second

    assert (await complete_set_up(client, header, code_of(client, first))).json() == WRONG_CODE
    assert (await complete_set_up(client, header, code_of(client, second))).status_code == 200


async def test_a_code_cannot_be_confirmed_before_set_up_began_nor_set_up_begun_over_an_authenticator(client):
    header = await signed_in(client, await add_user(client, "nina@example.com"))

    not_begun = await complete_set_up(client, header, "123456")

    assert not_begun.status_code == 409, not_begun.text
    assert not_begun.json() == {"detail": "Begin setting up an authenticator first.", "code": "set_up_refused"}

    secret = (await begin_set_up(client, header)).json()["secret"]
    await complete_set_up(client, header, code_of(client, secret))

    # The password alone must not replace an authenticator.
    again = await begin_set_up(client, header)
    assert again.status_code == 409, again.text
    assert again.json() == {"detail": "An authenticator is already set up.", "code": "set_up_refused"}
    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_the_database_holds_no_secret_in_the_clear(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")

    async with client.sessions() as session:
        [row] = (await session.execute(text("SELECT * FROM authenticators"))).all()

    assert all(secret not in str(value) for value in row)


UNREADABLE = {
    "detail": "Your authenticator can no longer be read by this wiki. Ask a system administrator to reset it.",
    "code": "authenticator_unreadable",
}


def add_a_newer_data_key(client: WikiClient, number: int) -> str:
    """Add a data key numbered `number` to the wiki's, as the operator does and restarts; the data keys now."""
    keys = with_a_newer_key(os.environ["WIKI_DATA_KEYS"], number)
    client.app.state.data_keys = DataKeys.parse(keys)
    return keys


async def test_a_secret_kept_under_a_key_no_longer_in_the_file_is_refused_with_what_to_do_and_is_not_a_failed_sign_in(
    client,
):
    secret = await add_user_with_authenticator(client, "nina@example.com")
    # As after the operator removed the data key it was written with.
    client.app.state.data_keys = DataKeys.parse(key_line(2))

    for _ in range(6):
        response = await sign_in(client, "nina@example.com", code=code_of(client, secret))

    assert response.status_code == 409
    assert response.json() == UNREADABLE


async def test_a_secret_moved_onto_another_user_is_refused_with_what_to_do(client):
    await add_user_with_authenticator(client, "nina@example.com")
    omars = await add_user_with_authenticator(client, "omar@example.com")
    async with client.sessions() as session:
        await session.execute(
            text(
                "UPDATE authenticators SET secret_encrypted = (SELECT a.secret_encrypted FROM authenticators a"
                " JOIN users u ON u.id = a.user_id WHERE u.email = 'nina@example.com')"
                " WHERE user_id = (SELECT id FROM users WHERE email = 'omar@example.com')"
            )
        )
        await session.commit()

    response = await sign_in(client, "omar@example.com", code=code_of(client, omars))

    assert response.status_code == 409
    assert response.json() == UNREADABLE


async def test_a_secret_written_under_an_older_data_key_still_accepts_codes_after_a_newer_one_is_added(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")

    add_a_newer_data_key(client, 2)

    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_a_new_secret_is_written_under_the_newest_data_key(client):
    older = await add_user_with_authenticator(client, "nina@example.com")
    keys = add_a_newer_data_key(client, 2)

    newer = await add_user_with_authenticator(client, "omar@example.com")

    # With the newest key alone, the secret set up after it was added is read and the one before it is not.
    client.app.state.data_keys = DataKeys.parse(keys.strip().splitlines()[-1])
    assert (await sign_in(client, "omar@example.com", code=code_of(client, newer))).status_code == 200
    assert (await sign_in(client, "nina@example.com", code=code_of(client, older))).json() == UNREADABLE


# Signing in


async def test_with_an_authenticator_the_password_alone_gives_no_session_and_leaves_the_count_as_it_was(client):
    await add_user_with_authenticator(client, "nina@example.com")
    for _ in range(4):
        assert (await sign_in(client, "nina@example.com", WRONG_PASSWORD)).status_code == 401

    response = await sign_in(client, "nina@example.com")

    assert response.status_code == 401
    assert response.json() == CODE_NEEDED
    assert session_cookie_in(response) is None
    # Neither cleared: the next failed sign-in is the fifth.
    assert (await sign_in(client, "nina@example.com", WRONG_PASSWORD)).status_code == 401
    assert (await sign_in(client, "nina@example.com")).json() == LOCKED_OUT


async def test_the_code_needed_answer_is_not_a_failed_sign_in(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")

    for _ in range(6):
        assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED

    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_the_right_password_with_the_right_code_gives_a_session_and_clears_the_count(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")
    for _ in range(4):
        assert (await sign_in(client, "nina@example.com", code=a_wrong_code(client, secret))).json() == WRONG_CODE

    response = await sign_in(client, "nina@example.com", code=code_of(client, secret))

    assert response.status_code == 200, response.text
    me = await client.get("/auth/me", headers=auth_header(session_token_in(response)))
    assert me.json()["email"] == "nina@example.com"
    # Cleared: four more wrong codes leave the address open.
    for _ in range(4):
        assert (await sign_in(client, "nina@example.com", code=a_wrong_code(client, secret))).status_code == 401
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED


async def test_five_wrong_codes_in_a_row_close_the_address_as_five_wrong_passwords_do(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")

    for _ in range(5):
        refused = await sign_in(client, "nina@example.com", code=a_wrong_code(client, secret))
        assert refused.status_code == 401
        assert refused.json() == WRONG_CODE

    locked_out = await sign_in(client, "nina@example.com", code=code_of(client, secret))
    assert locked_out.status_code == 429
    assert locked_out.json() == LOCKED_OUT


async def test_a_wrong_password_with_a_right_code_is_an_ordinary_failed_sign_in_and_says_nothing_about_codes(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")
    await add_user(client, "omar@example.com")

    with_authenticator = await sign_in(client, "nina@example.com", WRONG_PASSWORD, code_of(client, secret))
    without = await sign_in(client, "omar@example.com", WRONG_PASSWORD, "123456")

    assert with_authenticator.status_code == without.status_code == 401
    assert with_authenticator.json() == without.json() == {"detail": "Incorrect email or password"}
    # The code was not spent on it.
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_a_code_is_refused_the_second_time(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")
    code = code_of(client, secret)

    assert (await sign_in(client, "nina@example.com", code=code)).status_code == 200
    assert (await sign_in(client, "nina@example.com", code=code)).json() == WRONG_CODE

    # The next step's code works.
    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_a_code_sent_twice_at_the_same_moment_signs_in_once(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")
    code = code_of(client, secret)

    answers = await asyncio.gather(*(sign_in(client, "nina@example.com", code=code) for _ in range(4)))

    assert sorted(answer.status_code for answer in answers) == [200, 401, 401, 401]


async def test_the_first_code_of_set_up_does_not_sign_in_afterwards(client):
    header = await signed_in(client, await add_user(client, "nina@example.com"))
    secret = (await begin_set_up(client, header)).json()["secret"]
    code = code_of(client, secret)
    await complete_set_up(client, header, code)

    assert (await sign_in(client, "nina@example.com", code=code)).json() == WRONG_CODE


async def test_a_code_one_step_old_is_accepted_and_one_two_steps_old_is_not(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")
    # Past the step set-up spent, so that only age decides.
    client.clock.pass_(seconds=90)

    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret, steps_ago=2))).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret, steps_ago=1))).status_code == 200


async def test_a_code_one_step_early_is_accepted(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")

    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret, steps_ago=-1))).status_code == 200


async def test_a_code_typed_with_a_space_in_the_middle_is_accepted(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")
    code = code_of(client, secret)

    assert (await sign_in(client, "nina@example.com", code=f"{code[:3]} {code[3:]}")).status_code == 200


async def test_a_deactivated_user_is_refused_as_before_and_no_code_is_asked(client):
    secret = await add_user_with_authenticator(client, "nina@example.com")
    async with client.sessions() as session:
        await session.execute(text("UPDATE users SET is_active = false"))
        await session.commit()

    without_a_code = await sign_in(client, "nina@example.com")
    with_a_code = await sign_in(client, "nina@example.com", code=code_of(client, secret))

    assert without_a_code.status_code == with_a_code.status_code == 403
    assert without_a_code.json() == with_a_code.json() == {"detail": "User is disabled"}


async def test_an_authenticator_asks_a_code_of_its_own_user_only(client):
    await add_user_with_authenticator(client, "nina@example.com")
    await add_user(client, "omar@example.com")

    assert (await sign_in(client, "omar@example.com")).status_code == 200
