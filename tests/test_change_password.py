"""A signed-in user changes their own password."""

import asyncio

import pytest
from httpx import AsyncClient

from tests.api import (
    LOCKED_OUT,
    WikiClient,
    add_user,
    auth_header,
    from_elsewhere,
    session_token_in,
    sign_in_with_password,
    signed_in,
    token_in,
)
from tests.api import PASSWORD as OLD_PASSWORD
from tests.api import sign_in_from_elsewhere as sign_in_afresh

NEW_PASSWORD = "copper-window-harvest"


async def test_after_a_change_the_new_password_signs_in_and_the_old_one_does_not(client: AsyncClient):
    header = await signed_in(client, await add_user(client, "maria.petrova@example.com", full_name="Maria Petrova"))

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    assert response.status_code == 204, response.text
    assert (await sign_in_with_password(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 200
    assert (await sign_in_with_password(client, "maria.petrova@example.com", OLD_PASSWORD)).status_code == 401


async def test_a_change_ends_every_session_of_the_user_and_gives_the_browser_that_changed_it_a_new_one(
    client: AsyncClient,
):
    """Whoever knew the old password and signed in with it is signed out everywhere; whoever changed it stays."""
    maria = await add_user(client, "maria.petrova@example.com")
    header = await signed_in(client, maria)
    elsewhere = await signed_in(client, maria)

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    assert response.status_code == 204, response.text
    assert [(await client.get("/auth/me", headers=old)).status_code for old in (header, elsewhere)] == [401, 401]
    me = await client.get("/auth/me", headers=auth_header(session_token_in(response)))
    assert me.status_code == 200
    assert me.json()["email"] == "maria.petrova@example.com"


async def test_changing_the_password_makes_a_reset_link_emailed_before_invalid(client: AsyncClient):
    header = await signed_in(client, await add_user(client, "maria.petrova@example.com"))
    asked = await client.post("/auth/password-reset", json={"email": "maria.petrova@example.com"})
    assert asked.status_code == 204, asked.text
    token = token_in(client.mailer.sent[-1])

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    assert response.status_code == 204, response.text
    reset = await client.post(
        "/auth/password-reset/confirm", json={"token": token, "password": "whoever-holds-the-old-link"}
    )
    assert reset.status_code == 410, reset.text
    assert reset.json()["code"] == "reset_link_not_valid"
    assert (await sign_in_with_password(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 200


async def test_a_wrong_current_password_is_refused_and_nothing_changes(client: AsyncClient):
    header = await signed_in(client, await add_user(client, "maria.petrova@example.com"))

    response = await client.post(
        "/auth/password",
        json={"current_password": "not-the-current-one", "new_password": NEW_PASSWORD},
        headers=header,
    )

    # Not 401: that status means the session has ended, and this session is fine.
    assert response.status_code == 400, response.text
    assert response.json() == {"detail": "The current password is not correct", "code": "wrong_current_password"}
    assert (await sign_in_with_password(client, "maria.petrova@example.com", OLD_PASSWORD)).status_code == 200
    assert (await sign_in_with_password(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 401
    assert (await client.get("/auth/me", headers=header)).status_code == 200


@pytest.mark.parametrize(
    "new_password, requirement, message",
    [
        ("kvkvkvkvkvk", "too_short", "The password must be at least 12 characters long"),
        ("kv" * 64 + "k", "too_long", "The password must be at most 128 characters long"),
        ("QwertyUiop123", "unsafe", "The password is on the list of unsafe passwords"),
        ("copper-MARIA.petrova-window", "contains_email", "The password must not contain your email address"),
        ("copper-PETROVA-window", "contains_name", "The password must not contain your name"),
    ],
)
async def test_a_new_password_that_breaks_the_password_rule_is_refused_with_the_requirement(
    client: AsyncClient, new_password, requirement, message
):
    header = await signed_in(client, await add_user(client, "maria@example.com", full_name="Maria Petrova"))

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": new_password}, headers=header
    )

    assert response.status_code == 422, response.text
    assert response.json() == {"detail": message, "code": "password_refused", "requirement": requirement}
    assert (await sign_in_with_password(client, "maria@example.com", OLD_PASSWORD)).status_code == 200


async def test_a_wrong_current_password_is_reported_before_the_new_password_is_judged(client: AsyncClient):
    header = await signed_in(client, await add_user(client, "maria@example.com"))

    response = await client.post(
        "/auth/password", json={"current_password": "not-the-current-one", "new_password": "short"}, headers=header
    )

    assert response.status_code == 400, response.text


async def test_the_password_changed_is_always_the_signed_in_users_own(client: AsyncClient):
    maria = await signed_in(client, await add_user(client, "maria.petrova@example.com"))
    await signed_in(client, await add_user(client, "ivan@example.com"))

    # Naming someone else in the body changes nothing about whose password it is.
    response = await client.post(
        "/auth/password",
        json={
            "current_password": OLD_PASSWORD,
            "new_password": NEW_PASSWORD,
            "email": "ivan@example.com",
            "user_id": "00000000-0000-0000-0000-000000000000",
        },
        headers=maria,
    )

    assert response.status_code == 204, response.text
    assert (await sign_in_with_password(client, "ivan@example.com", OLD_PASSWORD)).status_code == 200
    assert (await sign_in_with_password(client, "ivan@example.com", NEW_PASSWORD)).status_code == 401
    assert (await sign_in_with_password(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 200


async def test_changing_a_password_needs_a_session(client: AsyncClient):
    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}
    )

    assert response.status_code == 401


# A wrong current password counts as a failed sign-in for the user's address (ADR-0009).

WRONG_PASSWORD = "not-the-current-one"


async def change_password(client: WikiClient, header: dict, current_password: str, new_password: str = NEW_PASSWORD):
    """Change the password from a client address nobody used before: one client address may try five times a minute."""
    async with from_elsewhere(client) as someone:
        return await someone.post(
            "/auth/password",
            json={"current_password": current_password, "new_password": new_password},
            headers=header,
        )


async def test_five_wrong_current_passwords_in_a_row_close_sign_in_for_the_users_address(client: WikiClient):
    header = await signed_in(client, await add_user(client, "maria@example.com"))

    for _ in range(5):
        # The fifth is itself answered as any wrong current password.
        assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400

    locked_out = await sign_in_afresh(client, "maria@example.com", OLD_PASSWORD)
    assert locked_out.status_code == 429
    assert locked_out.json() == LOCKED_OUT


async def test_of_many_wrong_current_passwords_sent_at_the_same_moment_only_five_are_judged(client: WikiClient):
    header = await signed_in(client, await add_user(client, "maria@example.com"))

    answers = await asyncio.gather(*(change_password(client, header, WRONG_PASSWORD) for _ in range(12)))

    assert sorted(answer.status_code for answer in answers) == [400] * 5 + [429] * 7


async def test_failed_sign_ins_and_wrong_current_passwords_add_up_in_one_count(client: WikiClient):
    header = await signed_in(client, await add_user(client, "maria@example.com"))

    assert (await sign_in_afresh(client, "maria@example.com", WRONG_PASSWORD)).status_code == 401
    assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400
    assert (await sign_in_afresh(client, "MARIA@example.com", WRONG_PASSWORD)).status_code == 401
    assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400
    assert (await sign_in_afresh(client, "maria@example.com", OLD_PASSWORD)).status_code == 200

    # The successful sign-in cleared the count: four more leave the address open.
    for _ in range(2):
        assert (await sign_in_afresh(client, "maria@example.com", WRONG_PASSWORD)).status_code == 401
        assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400
    assert (await sign_in_afresh(client, "maria@example.com", OLD_PASSWORD)).status_code == 200

    for _ in range(2):
        assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400
        assert (await sign_in_afresh(client, "maria@example.com", WRONG_PASSWORD)).status_code == 401
    assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400
    assert (await sign_in_afresh(client, "maria@example.com", OLD_PASSWORD)).status_code == 429


async def test_during_a_lockout_the_change_is_refused_whatever_the_current_password_and_the_session_keeps_working(
    client: WikiClient, clock
):
    header = await signed_in(client, await add_user(client, "maria@example.com"))
    for _ in range(5):
        await sign_in_afresh(client, "maria@example.com", WRONG_PASSWORD)

    with_the_right_password = await change_password(client, header, OLD_PASSWORD)
    with_a_wrong_password = await change_password(client, header, WRONG_PASSWORD)

    assert with_the_right_password.status_code == 429
    assert with_the_right_password.json() == LOCKED_OUT
    assert with_a_wrong_password.status_code == 429
    assert with_a_wrong_password.json() == LOCKED_OUT
    me = await client.get("/auth/me", headers=header)
    assert me.status_code == 200
    assert me.json()["email"] == "maria@example.com"

    # The lockout ends when it would have without those attempts, and the password is the old one.
    clock.pass_(minutes=15)
    assert (await sign_in_afresh(client, "maria@example.com", NEW_PASSWORD)).status_code == 401
    assert (await sign_in_afresh(client, "maria@example.com", OLD_PASSWORD)).status_code == 200


async def test_a_successful_change_clears_the_count(client: WikiClient):
    header = await signed_in(client, await add_user(client, "maria@example.com"))
    for _ in range(4):
        assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400

    changed = await change_password(client, header, OLD_PASSWORD)
    assert changed.status_code == 204
    header = auth_header(session_token_in(changed))

    for _ in range(4):
        assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400
    assert (await sign_in_afresh(client, "maria@example.com", NEW_PASSWORD)).status_code == 200


async def test_a_new_password_the_rule_refuses_neither_counts_nor_clears_the_count(client: WikiClient):
    header = await signed_in(client, await add_user(client, "maria@example.com"))
    for _ in range(4):
        assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400

    assert (await change_password(client, header, OLD_PASSWORD, "short")).status_code == 422
    assert (await sign_in_afresh(client, "maria@example.com", OLD_PASSWORD)).status_code == 200

    for _ in range(4):
        assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400
    assert (await change_password(client, header, OLD_PASSWORD, "short")).status_code == 422
    assert (await change_password(client, header, WRONG_PASSWORD)).status_code == 400
    assert (await sign_in_afresh(client, "maria@example.com", OLD_PASSWORD)).status_code == 429
