"""Recovery codes are a way back in: each is accepted once in place of a code from the authenticator.

Over the HTTP API, as tests/test_two_step_sign_in.py, whose helpers these tests use.
"""

import asyncio
import re

from sqlalchemy import text

from tests.api import LOCKED_OUT, PASSWORD, WRONG_PASSWORD, WikiClient, add_user, auth_header, from_elsewhere, security_events, session_token_in, signed_in
from tests.test_two_step_sign_in import (
    CODE_NEEDED,
    WRONG_CODE,
    a_wrong_code,
    begin_set_up,
    code_of,
    complete_set_up,
    sign_in,
)

# Well-formed, and nobody's.
NOT_A_RECOVERY_CODE = "AAAA-AAAA-AAAA-AAAA"


async def add_user_with_recovery_codes(client: WikiClient, email: str) -> tuple[dict, str, list[str]]:
    """Store a user and set up their authenticator over HTTP: their session's header, the secret, the recovery codes.

    The clock then moves one step on, past the code set-up spent.
    """
    header = await signed_in(client, await add_user(client, email))
    secret = (await begin_set_up(client, header)).json()["secret"]
    completed = await complete_set_up(client, header, code_of(client, secret))
    assert completed.status_code == 200, completed.text
    client.clock.pass_(seconds=30)
    return header, secret, completed.json()["recovery_codes"]


async def test_completing_set_up_returns_ten_recovery_codes_and_no_later_request_returns_them_again(client):
    header, secret, codes = await add_user_with_recovery_codes(client, "nina@example.com")

    assert len(set(codes)) == 10
    # 80 random bits each, in groups for reading.
    assert all(re.fullmatch(r"[A-Z2-7]{4}(-[A-Z2-7]{4}){3}", code) for code in codes)

    me = await client.get("/auth/me", headers=header)
    again = await complete_set_up(client, header, code_of(client, secret))
    assert again.status_code == 409
    assert all(code not in me.text + again.text for code in codes)


async def test_the_database_holds_no_recovery_code_in_the_clear(client):
    _, _, codes = await add_user_with_recovery_codes(client, "nina@example.com")

    async with client.sessions() as session:
        rows = (await session.execute(text("SELECT * FROM recovery_codes"))).all()

    assert len(rows) == 10
    stored = " ".join(str(value) for row in rows for value in row).upper()
    assert all(code not in stored and code.replace("-", "") not in stored for code in codes)


# Signing in


async def test_a_recovery_code_with_the_right_password_signs_in_once_and_says_how_many_are_left(client):
    _, _, codes = await add_user_with_recovery_codes(client, "nina@example.com")

    response = await sign_in(client, "nina@example.com", code=codes[0])

    assert response.status_code == 200, response.text
    assert response.json()["recovery_codes_left"] == 9
    me = await client.get("/auth/me", headers=auth_header(session_token_in(response)))
    assert me.json()["email"] == "nina@example.com"

    again = await sign_in(client, "nina@example.com", code=codes[0])
    assert again.status_code == 401
    assert again.json() == WRONG_CODE


async def test_after_a_recovery_code_the_authenticator_and_the_other_nine_codes_still_work(client):
    _, secret, codes = await add_user_with_recovery_codes(client, "nina@example.com")
    assert (await sign_in(client, "nina@example.com", code=codes[0])).status_code == 200

    with_the_authenticator = await sign_in(client, "nina@example.com", code=code_of(client, secret))
    assert with_the_authenticator.status_code == 200
    # Said only after a recovery code.
    assert with_the_authenticator.json()["recovery_codes_left"] is None
    # The password alone is still not enough.
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED

    left = [(await sign_in(client, "nina@example.com", code=code)).json()["recovery_codes_left"] for code in codes[1:]]
    assert left == [8, 7, 6, 5, 4, 3, 2, 1, 0]


async def test_the_user_is_emailed_that_a_recovery_code_was_used_and_how_many_are_left_and_it_is_recorded(
    client, mailer
):
    _, _, codes = await add_user_with_recovery_codes(client, "nina@example.com")
    mailer.sent.clear()

    await sign_in(client, "nina@example.com", code=codes[0])

    [email] = mailer.sent
    assert email.to == "nina@example.com"
    assert email.subject == "A recovery code was used to sign in to your account at Course Work Wiki"
    assert "9 recovery codes are left." in email.text and "9 recovery codes are left." in email.html
    assert "If this was not you, tell a system administrator." in email.text
    assert all(code not in email.text + email.html for code in codes)
    signed_in_with, used = (await security_events(client))[:2]
    assert (used["type"], used["actor"]["email"], used["details"]) == ("recovery_code_used", "nina@example.com", {"left": 9})
    assert (signed_in_with["type"], signed_in_with["details"]) == ("sign_in_succeeded", {"recovery_code": True})

    for code in codes[1:9]:
        await sign_in(client, "nina@example.com", code=code)
    assert "1 recovery code is left." in mailer.sent[-1].text


async def test_a_recovery_code_typed_in_another_letter_case_or_without_its_separators_is_accepted(client):
    _, _, codes = await add_user_with_recovery_codes(client, "nina@example.com")

    assert (await sign_in(client, "nina@example.com", code=codes[0].lower())).status_code == 200
    assert (await sign_in(client, "nina@example.com", code=codes[1].replace("-", ""))).status_code == 200
    assert (await sign_in(client, "nina@example.com", code=f" {codes[2].replace('-', ' ').lower()} ")).status_code == 200
    # However it is typed, it is the same code, and spent.
    assert (await sign_in(client, "nina@example.com", code=codes[0])).json() == WRONG_CODE


async def test_a_wrong_recovery_code_counts_as_a_failed_sign_in(client, mailer):
    _, _, codes = await add_user_with_recovery_codes(client, "nina@example.com")
    mailer.sent.clear()

    for _ in range(5):
        refused = await sign_in(client, "nina@example.com", code=NOT_A_RECOVERY_CODE)
        assert refused.status_code == 401
        assert refused.json() == WRONG_CODE

    locked_out = await sign_in(client, "nina@example.com", code=codes[0])
    assert locked_out.status_code == 429
    assert locked_out.json() == LOCKED_OUT
    assert mailer.sent == []


async def test_a_recovery_code_is_not_spent_on_a_wrong_password_and_clears_the_count_when_it_signs_in(client):
    _, _, codes = await add_user_with_recovery_codes(client, "nina@example.com")
    for _ in range(4):
        refused = await sign_in(client, "nina@example.com", WRONG_PASSWORD, codes[0])
        assert refused.json() == {"detail": "Incorrect email or password"}

    assert (await sign_in(client, "nina@example.com", code=codes[0])).status_code == 200

    # Cleared: four more failures leave the address open.
    for _ in range(4):
        assert (await sign_in(client, "nina@example.com", code=NOT_A_RECOVERY_CODE)).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED


async def test_a_recovery_code_sent_twice_at_the_same_moment_signs_in_once(client):
    _, _, codes = await add_user_with_recovery_codes(client, "nina@example.com")

    answers = await asyncio.gather(*(sign_in(client, "nina@example.com", code=codes[0]) for _ in range(4)))

    assert sorted(answer.status_code for answer in answers) == [200, 401, 401, 401]


async def test_a_recovery_code_is_its_own_users_only(client):
    _, _, ninas = await add_user_with_recovery_codes(client, "nina@example.com")
    await add_user_with_recovery_codes(client, "omar@example.com")

    assert (await sign_in(client, "omar@example.com", code=ninas[0])).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=ninas[0])).status_code == 200


# A new set


async def new_recovery_codes(client: WikiClient, header: dict, code: str, password: str = PASSWORD):
    async with from_elsewhere(client) as someone:
        return await someone.post(
            "/auth/authenticator/recovery-codes", json={"password": password, "code": code}, headers=header
        )


async def test_a_new_set_takes_the_password_and_a_code_and_then_the_old_codes_fail_and_the_new_ones_work(client, mailer):
    header, secret, old = await add_user_with_recovery_codes(client, "nina@example.com")
    assert (await sign_in(client, "nina@example.com", code=old[0])).status_code == 200
    mailer.sent.clear()

    response = await new_recovery_codes(client, header, code_of(client, secret))

    assert response.status_code == 200, response.text
    new = response.json()["recovery_codes"]
    assert len(set(new)) == 10
    assert not set(new) & set(old)
    # Not one of the occasions a notice is emailed for.
    assert mailer.sent == []
    assert (await sign_in(client, "nina@example.com", code=old[1])).json() == WRONG_CODE
    # A full set again, whatever was used of the old one.
    assert (await sign_in(client, "nina@example.com", code=new[0])).json()["recovery_codes_left"] == 9
    # The authenticator is as it was.
    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


async def test_a_new_set_is_refused_on_a_wrong_password_or_a_wrong_code_and_each_counts_as_a_failed_sign_in(client):
    header, secret, old = await add_user_with_recovery_codes(client, "nina@example.com")

    for _ in range(2):
        refused = await new_recovery_codes(client, header, code_of(client, secret), WRONG_PASSWORD)
        assert refused.status_code == 400, refused.text
        assert refused.json() == {"detail": "The current password is not correct", "code": "wrong_current_password"}
    # The code was not spent on a wrong password. A recovery code is not a code from the authenticator.
    for wrong in (a_wrong_code(client, secret), old[0], old[0]):
        refused = await new_recovery_codes(client, header, wrong)
        # Not 401: that status means the session has ended, and this session is fine.
        assert refused.status_code == 400, refused.text
        assert refused.json() == WRONG_CODE

    # Five failures: the address is closed, and so is asking for a new set.
    assert (await sign_in(client, "nina@example.com", code=old[0])).json() == LOCKED_OUT
    during_the_lockout = await new_recovery_codes(client, header, code_of(client, secret))
    assert during_the_lockout.status_code == 429
    assert during_the_lockout.json() == LOCKED_OUT

    # Nothing was voided on the way.
    client.clock.pass_(minutes=16)
    assert (await sign_in(client, "nina@example.com", code=old[0])).status_code == 200


async def test_a_new_set_needs_a_session_and_an_authenticator(client):
    without_a_session = await client.post("/auth/authenticator/recovery-codes", json={"password": PASSWORD, "code": "1"})
    assert without_a_session.status_code == 401

    header = await signed_in(client, await add_user(client, "omar@example.com"))
    without_an_authenticator = await new_recovery_codes(client, header, "123456")
    assert without_an_authenticator.status_code == 409, without_an_authenticator.text
    assert without_an_authenticator.json() == {"detail": "No authenticator is set up.", "code": "no_authenticator"}
