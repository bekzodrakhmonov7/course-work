"""A signed-in user changes their own password."""

import pytest
from httpx import AsyncClient

from tests.api import PASSWORD as OLD_PASSWORD
from tests.api import add_system_administrator, add_user, signed_in, token_in

NEW_PASSWORD = "copper-window-harvest"


async def sign_in(client: AsyncClient, email: str, password: str):
    return await client.post("/auth/token", data={"username": email, "password": password})


async def test_after_a_change_the_new_password_signs_in_and_the_old_one_does_not(client: AsyncClient):
    header = signed_in(await add_user(client, "maria.petrova@example.com", full_name="Maria Petrova"))

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    assert response.status_code == 204, response.text
    assert (await sign_in(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 200
    assert (await sign_in(client, "maria.petrova@example.com", OLD_PASSWORD)).status_code == 401


async def test_a_system_administrator_changes_their_own_password_the_same_way(client: AsyncClient):
    header = signed_in(await add_system_administrator(client, "root@example.com"))

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    assert response.status_code == 204, response.text
    assert (await sign_in(client, "root@example.com", NEW_PASSWORD)).status_code == 200


async def test_the_session_that_changed_the_password_keeps_working(client: AsyncClient):
    header = signed_in(await add_user(client, "maria.petrova@example.com"))

    await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    me = await client.get("/auth/me", headers=header)
    assert me.status_code == 200
    assert me.json()["email"] == "maria.petrova@example.com"


async def test_changing_the_password_makes_a_reset_link_emailed_before_invalid(client: AsyncClient):
    header = signed_in(await add_user(client, "maria.petrova@example.com"))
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
    assert (await sign_in(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 200


async def test_a_wrong_current_password_is_refused_and_nothing_changes(client: AsyncClient):
    header = signed_in(await add_user(client, "maria.petrova@example.com"))

    response = await client.post(
        "/auth/password",
        json={"current_password": "not-the-current-one", "new_password": NEW_PASSWORD},
        headers=header,
    )

    # Not 401: that status means the session has ended, and this session is fine.
    assert response.status_code == 400, response.text
    assert response.json() == {"detail": "The current password is not correct", "code": "wrong_current_password"}
    assert (await sign_in(client, "maria.petrova@example.com", OLD_PASSWORD)).status_code == 200
    assert (await sign_in(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 401
    assert (await client.get("/auth/me", headers=header)).status_code == 200


@pytest.mark.parametrize(
    "new_password, requirement, message",
    [
        ("kvkvkvkvkvk", "too_short", "The password must be at least 12 characters long"),
        ("kv" * 64 + "k", "too_long", "The password must be at most 128 characters long"),
        ("QwertyUiop123", "unsafe", "The password is on the list of unsafe passwords"),
        ("copper-MARIA.petrova-window", "contains_email", "The password must not contain your email address"),
        ("copper-maria PETROVA-window", "contains_name", "The password must not contain your name"),
    ],
)
async def test_a_new_password_that_breaks_the_password_rule_is_refused_with_the_requirement(
    client: AsyncClient, new_password, requirement, message
):
    header = signed_in(await add_user(client, "maria.petrova@example.com", full_name="Maria Petrova"))

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": new_password}, headers=header
    )

    assert response.status_code == 422, response.text
    assert response.json() == {"detail": message, "code": "password_refused", "requirement": requirement}
    assert (await sign_in(client, "maria.petrova@example.com", OLD_PASSWORD)).status_code == 200


async def test_a_wrong_current_password_is_reported_before_the_new_password_is_judged(client: AsyncClient):
    header = signed_in(await add_user(client, "maria.petrova@example.com"))

    response = await client.post(
        "/auth/password", json={"current_password": "not-the-current-one", "new_password": "short"}, headers=header
    )

    assert response.status_code == 400, response.text


async def test_the_password_changed_is_always_the_signed_in_users_own(client: AsyncClient):
    maria = signed_in(await add_user(client, "maria.petrova@example.com"))
    signed_in(await add_user(client, "ivan@example.com"))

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
    assert (await sign_in(client, "ivan@example.com", OLD_PASSWORD)).status_code == 200
    assert (await sign_in(client, "ivan@example.com", NEW_PASSWORD)).status_code == 401
    assert (await sign_in(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 200


async def test_changing_a_password_needs_a_session(client: AsyncClient):
    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}
    )

    assert response.status_code == 401
