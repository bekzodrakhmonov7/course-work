"""A remembered browser is not asked for a code, for seven days from the code it was remembered with (ADR-0011).

Over the HTTP API, as tests/test_two_step_sign_in.py, whose helpers these tests use.
"""

import pytest
from sqlalchemy import text

from tests.api import (
    LOCKED_OUT,
    PASSWORD,
    WRONG_PASSWORD,
    WikiClient,
    add_system_administrator,
    add_user,
    auth_header,
    from_elsewhere,
    session_token_in,
    signed_in,
    token_in,
)
from tests.test_moving_and_turning_off_an_authenticator import move, turn_off
from tests.test_recovery_codes import add_user_with_recovery_codes
from tests.test_two_step_sign_in import CODE_NEEDED, begin_set_up, code_of, complete_set_up

NEW_PASSWORD = "another-long-secure-password"


async def sign_in(
    client: WikiClient,
    email: str,
    password: str = PASSWORD,
    *,
    code: str | None = None,
    remember: bool = False,
    browser: str | None = None,
):
    """Sign in from a client address of its own. `browser` is the remembered-browser token the browser kept."""
    form = {"username": email, "password": password}
    if code is not None:
        form["code"] = code
    if remember:
        form["remember_browser"] = "true"
    if browser is not None:
        form["remembered_browser_token"] = browser
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/token", data=form)


async def add_user_with_remembered_browser(client: WikiClient, email: str) -> tuple[dict, str, str]:
    """Store a user with an authenticator and remember a browser: their session's header, the secret, the token.

    The clock then moves one step on, past the code the browser was remembered with.
    """
    header, secret, _ = await add_user_with_recovery_codes(client, email)
    response = await sign_in(client, email, code=code_of(client, secret), remember=True)
    assert response.status_code == 200, response.text
    client.clock.pass_(seconds=30)
    return header, secret, response.json()["remembered_browser_token"]


async def forget_all_browsers(client: WikiClient, header: dict):
    return await client.delete("/auth/remembered-browsers", headers=header)


async def test_a_right_code_with_the_request_to_remember_returns_a_token_and_without_the_request_none(client):
    _, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")

    not_asked = await sign_in(client, "nina@example.com", code=code_of(client, secret))
    assert not_asked.status_code == 200, not_asked.text
    assert not_asked.json()["remembered_browser_token"] is None

    client.clock.pass_(seconds=30)
    asked = await sign_in(client, "nina@example.com", code=code_of(client, secret), remember=True)
    assert asked.status_code == 200, asked.text
    # Too long to guess.
    assert len(asked.json()["remembered_browser_token"]) >= 43


async def test_the_token_with_the_right_password_signs_in_without_a_code(client):
    _, _, token = await add_user_with_remembered_browser(client, "nina@example.com")

    response = await sign_in(client, "nina@example.com", browser=token)

    assert response.status_code == 200, response.text
    me = await client.get("/auth/me", headers=auth_header(session_token_in(response)))
    assert me.json()["email"] == "nina@example.com"
    # Signing in remembers nothing anew: the token the browser has is the one that counts.
    assert response.json()["remembered_browser_token"] is None
    # Another browser, and one that made its token up, are asked for the code.
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", browser="not-a-token")).json() == CODE_NEEDED


async def test_the_token_with_a_wrong_password_is_an_ordinary_failed_sign_in(client):
    _, _, token = await add_user_with_remembered_browser(client, "nina@example.com")

    for _ in range(5):
        refused = await sign_in(client, "nina@example.com", WRONG_PASSWORD, browser=token)
        assert refused.status_code == 401
        assert refused.json() == {"detail": "Incorrect email or password"}

    assert (await sign_in(client, "nina@example.com", browser=token)).json() == LOCKED_OUT


async def test_the_token_of_one_user_does_nothing_for_another(client):
    _, _, ninas = await add_user_with_remembered_browser(client, "nina@example.com")
    await add_user_with_remembered_browser(client, "omar@example.com")

    assert (await sign_in(client, "omar@example.com", browser=ninas)).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", browser=ninas)).status_code == 200


async def test_the_token_works_on_day_6_and_not_on_day_8_however_many_sign_ins_were_made_in_between(client):
    _, _, token = await add_user_with_remembered_browser(client, "nina@example.com")

    for _ in range(6):
        client.clock.pass_(days=1)
        assert (await sign_in(client, "nina@example.com", browser=token)).status_code == 200

    client.clock.pass_(days=2)
    assert (await sign_in(client, "nina@example.com", browser=token)).json() == CODE_NEEDED


async def test_a_sign_in_with_a_recovery_code_returns_no_token_even_when_asked_to_remember(client):
    _, _, recovery_codes = await add_user_with_recovery_codes(client, "nina@example.com")

    response = await sign_in(client, "nina@example.com", code=recovery_codes[0], remember=True)

    assert response.status_code == 200, response.text
    assert response.json()["recovery_codes_left"] == 9
    assert response.json()["remembered_browser_token"] is None


async def test_a_user_without_an_authenticator_has_no_browser_remembered(client):
    await add_user(client, "omar@example.com")

    response = await sign_in(client, "omar@example.com", code="123456", remember=True)

    assert response.status_code == 200, response.text
    assert response.json()["remembered_browser_token"] is None


async def test_forget_all_browsers_makes_every_token_of_the_user_useless_and_nobody_elses(client):
    header, secret, first = await add_user_with_remembered_browser(client, "nina@example.com")
    second = (await sign_in(client, "nina@example.com", code=code_of(client, secret), remember=True)).json()[
        "remembered_browser_token"
    ]
    _, _, omars = await add_user_with_remembered_browser(client, "omar@example.com")
    assert (await sign_in(client, "nina@example.com", browser=second)).status_code == 200

    response = await forget_all_browsers(client, header)

    assert response.status_code == 204, response.text
    assert (await sign_in(client, "nina@example.com", browser=first)).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", browser=second)).json() == CODE_NEEDED
    assert (await sign_in(client, "omar@example.com", browser=omars)).status_code == 200


async def test_forgetting_all_browsers_needs_a_session(client):
    assert (await client.delete("/auth/remembered-browsers")).status_code == 401


# What else forgets


async def change_the_password(client: WikiClient, header: dict, secret: str, user: dict) -> None:
    response = await client.post(
        "/auth/password", json={"current_password": PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )
    assert response.status_code == 204, response.text


async def reset_the_password(client: WikiClient, header: dict, secret: str, user: dict) -> None:
    await client.post("/auth/password-reset", json={"email": user["email"]})
    response = await client.post(
        "/auth/password-reset/confirm", json={"token": token_in(client.mailer.sent[-1]), "password": NEW_PASSWORD}
    )
    assert response.status_code == 204, response.text


async def move_the_authenticator(client: WikiClient, header: dict, secret: str, user: dict) -> None:
    await move(client, header, secret)


async def turn_the_authenticator_off(client: WikiClient, header: dict, secret: str, user: dict) -> None:
    assert (await turn_off(client, header, code_of(client, secret))).status_code == 204
    # Turned off, the password alone signs in; the question is what the token is worth once one is set up again.
    client.clock.pass_(seconds=30)
    new_secret = (await begin_set_up(client, header)).json()["secret"]
    assert (await complete_set_up(client, header, code_of(client, new_secret))).status_code == 200


async def deactivate_and_activate_again(client: WikiClient, header: dict, secret: str, user: dict) -> None:
    administrator = await signed_in(client, await add_system_administrator(client, "ada@example.com"))
    for is_active in (False, True):
        response = await client.patch(f"/users/{user['id']}", json={"is_active": is_active}, headers=administrator)
        assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    ("event", "password_after"),
    [
        (change_the_password, NEW_PASSWORD),
        (reset_the_password, NEW_PASSWORD),
        (move_the_authenticator, PASSWORD),
        (turn_the_authenticator_off, PASSWORD),
        (deactivate_and_activate_again, PASSWORD),
    ],
)
async def test_the_token_is_useless_after(client, event, password_after):
    header, secret, token = await add_user_with_remembered_browser(client, "nina@example.com")
    user = (await client.get("/auth/me", headers=header)).json()

    await event(client, header, secret, user)

    response = await sign_in(client, "nina@example.com", password_after, browser=token)
    assert response.status_code == 401
    assert response.json() == CODE_NEEDED


# What is kept


async def test_the_database_holds_no_token_in_the_clear(client):
    _, _, token = await add_user_with_remembered_browser(client, "nina@example.com")

    async with client.sessions() as session:
        rows = (await session.execute(text("SELECT * FROM remembered_browsers"))).all()

    assert len(rows) == 1
    assert token not in " ".join(str(value) for row in rows for value in row)


async def test_remembering_a_browser_deletes_the_records_too_old_to_count_under_any_period(client):
    await add_user_with_remembered_browser(client, "nina@example.com")
    client.clock.pass_(days=29)
    _, secret, _ = await add_user_with_recovery_codes(client, "omar@example.com")

    async def records() -> int:
        async with client.sessions() as session:
            return await session.scalar(text("SELECT count(*) FROM remembered_browsers"))

    # Past the seven days, yet a system administrator may set up to thirty: kept.
    await sign_in(client, "omar@example.com", code=code_of(client, secret), remember=True)
    assert await records() == 2

    client.clock.pass_(days=2)
    await sign_in(client, "omar@example.com", code=code_of(client, secret), remember=True)
    assert await records() == 3 - 1
