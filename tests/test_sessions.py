"""A session is a row on the server and a cookie scripts cannot read (docs/adr/0020).

It ends after 30 minutes without a request, 12 hours after sign-in whatever its use, and at once on sign-out, on a
change or reset of the password and on deactivation.
"""

import hashlib
from uuid import UUID

from sqlalchemy import select

from course_work.models import SignInSession
from course_work.services.sessions import COOKIE_NAME
from tests.api import (
    PASSWORD,
    WikiClient,
    add_system_administrator,
    add_user,
    auth_header,
    from_elsewhere,
    session_cookie_in,
    session_token_in,
    signed_in,
    token_in,
    token_of,
)
from tests.test_accepting_invitations import accept, invited
from tests.test_two_step_sign_in import code_of, complete_set_up, sign_in
from tests.test_two_step_sign_in_requirement import require_of_everyone

NEW_PASSWORD = "copper-window-harvest"


async def me(client: WikiClient, header: dict):
    return await client.get("/auth/me", headers=header)


async def sessions_of(client: WikiClient, user: dict) -> list[SignInSession]:
    async with client.sessions() as session:
        return list(
            await session.scalars(select(SignInSession).where(SignInSession.user_id == UUID(user["id"])))
        )


def set_cookie_header(response) -> str:
    """The Set-Cookie header of the session cookie."""
    return next(h for h in response.headers.get_list("set-cookie") if h.startswith(f"{COOKIE_NAME}="))


# The cookie


async def test_sign_in_sets_an_http_only_secure_strict_cookie_for_12_hours_and_the_body_carries_no_token(client):
    await add_user(client, "nina@example.com")

    response = await sign_in(client, "nina@example.com")

    assert response.status_code == 200, response.text
    token = session_token_in(response)
    attributes = [part.strip().lower() for part in set_cookie_header(response).split(";")[1:]]
    assert "httponly" in attributes
    assert "secure" in attributes
    assert "samesite=strict" in attributes
    assert "path=/" in attributes
    assert "max-age=43200" in attributes
    assert response.json() == {"set_up_due": False, "recovery_codes_left": None, "remembered_browser_token": None}
    assert token not in response.text


async def test_the_cookies_session_reaches_who_am_i(client):
    await add_user(client, "nina@example.com")
    token = session_token_in(await sign_in(client, "nina@example.com"))

    response = await me(client, auth_header(token))

    assert response.status_code == 200, response.text
    assert response.json()["email"] == "nina@example.com"


async def test_no_cookie_an_unknown_token_and_a_bearer_header_are_not_a_session(client):
    header = await signed_in(client, await add_user(client, "nina@example.com"))

    assert (await client.get("/auth/me")).status_code == 401
    assert (await me(client, auth_header("no-such-token"))).status_code == 401
    bearer = await me(client, {"Authorization": f"Bearer {token_of(header)}"})
    assert bearer.status_code == 401, bearer.text


async def test_only_a_hash_of_the_token_is_stored(client):
    nina = await add_user(client, "nina@example.com")
    token = session_token_in(await sign_in(client, "nina@example.com"))

    [row] = await sessions_of(client, nina)

    assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in {row.token_hash, str(row.user_id), str(row.started_at), str(row.last_used_at)}


# Ending on its own


async def test_a_session_used_within_30_minutes_keeps_going_and_one_unused_for_30_minutes_ends(client, clock):
    nina = await add_user(client, "nina@example.com")
    header = await signed_in(client, nina)

    for _ in range(4):
        clock.pass_(minutes=29)
        assert (await me(client, header)).status_code == 200
    clock.pass_(minutes=30)

    assert (await me(client, header)).status_code == 401
    assert await sessions_of(client, nina) == []
    # Using it again does not bring it back.
    clock.pass_(minutes=-29)
    assert (await me(client, header)).status_code == 401


async def test_a_session_used_every_20_minutes_still_ends_12_hours_after_sign_in(client, clock):
    nina = await add_user(client, "nina@example.com")
    header = await signed_in(client, nina)

    for _ in range(35):  # 11 h 40 min
        clock.pass_(minutes=20)
        assert (await me(client, header)).status_code == 200
    clock.pass_(minutes=20)

    assert (await me(client, header)).status_code == 401
    assert await sessions_of(client, nina) == []


# Ending at once


async def test_signing_out_ends_the_session_and_drops_its_cookie_and_other_sessions_keep_working(client):
    nina = await add_user(client, "nina@example.com")
    here = await signed_in(client, nina)
    elsewhere = await signed_in(client, nina)

    response = await client.post("/auth/sign-out", headers=here)

    assert response.status_code == 204, response.text
    assert session_cookie_in(response) == ""
    assert (await me(client, here)).status_code == 401
    assert (await me(client, elsewhere)).status_code == 200
    assert len(await sessions_of(client, nina)) == 1


async def test_signing_out_without_a_session_is_answered_the_same(client):
    assert (await client.post("/auth/sign-out")).status_code == 204
    unknown = await client.post("/auth/sign-out", headers=auth_header("no-such-token"))
    assert unknown.status_code == 204
    assert session_cookie_in(unknown) == ""


async def test_changing_the_password_ends_every_session_and_gives_this_browser_a_new_one(client):
    nina = await add_user(client, "nina@example.com")
    here = await signed_in(client, nina)
    other_browser = await signed_in(client, nina)

    response = await client.post(
        "/auth/password", json={"current_password": PASSWORD, "new_password": NEW_PASSWORD}, headers=here
    )

    assert response.status_code == 204, response.text
    new = auth_header(session_token_in(response))
    assert (await me(client, other_browser)).status_code == 401
    assert (await me(client, here)).status_code == 401
    assert (await me(client, new)).status_code == 200
    assert len(await sessions_of(client, nina)) == 1


async def test_a_password_reset_ends_every_session_of_the_user(client, mailer):
    nina = await add_user(client, "nina@example.com")
    one, two = await signed_in(client, nina), await signed_in(client, nina)
    assert (await client.post("/auth/password-reset", json={"email": "nina@example.com"})).status_code == 204

    reset = await client.post(
        "/auth/password-reset/confirm", json={"token": token_in(mailer.sent[-1]), "password": NEW_PASSWORD}
    )

    assert reset.status_code == 204, reset.text
    assert session_cookie_in(reset) is None
    assert (await me(client, one)).status_code == 401
    assert (await me(client, two)).status_code == 401
    assert await sessions_of(client, nina) == []


async def test_deactivating_a_user_ends_every_session_and_reactivating_does_not_bring_them_back(client):
    root = await signed_in(client, await add_system_administrator(client, "root@example.com"))
    nina = await add_user(client, "nina@example.com")
    one, two = await signed_in(client, nina), await signed_in(client, nina)

    off = await client.patch(f"/users/{nina['id']}", json={"is_active": False}, headers=root)
    assert off.status_code == 200, off.text
    assert await sessions_of(client, nina) == []
    on = await client.patch(f"/users/{nina['id']}", json={"is_active": True}, headers=root)
    assert on.status_code == 200, on.text

    assert (await me(client, one)).status_code == 401
    assert (await me(client, two)).status_code == 401
    assert (await me(client, root)).status_code == 200


async def test_signing_in_ends_the_session_the_browser_carried_in(client):
    nina = await add_user(client, "nina@example.com")
    planted = await signed_in(client, await add_user(client, "mallory@example.com"))
    own_earlier = await signed_in(client, nina)

    async with from_elsewhere(client) as browser:
        response = await browser.post(
            "/auth/token", data={"username": "nina@example.com", "password": PASSWORD}, headers=planted
        )

    assert response.status_code == 200, response.text
    new = auth_header(session_token_in(response))
    assert token_of(new) != token_of(planted)
    assert (await me(client, planted)).status_code == 401
    assert (await me(client, new)).json()["email"] == "nina@example.com"
    # A session of another browser is not the one carried in.
    assert (await me(client, own_earlier)).status_code == 200


# Opening one otherwise


async def test_completing_set_up_in_a_set_up_session_replaces_it_with_an_ordinary_one(client):
    await require_of_everyone(client)
    nina = await add_user(client, "nina@example.com")
    signing_in = await sign_in(client, "nina@example.com")
    assert signing_in.json()["set_up_due"] is True
    set_up_session = auth_header(session_token_in(signing_in))

    async with from_elsewhere(client) as someone:
        begun = await someone.post("/auth/authenticator/set-up", json={}, headers=set_up_session)
    assert begun.status_code == 200, begun.text
    completed = await complete_set_up(client, set_up_session, code_of(client, begun.json()["secret"]))

    assert completed.status_code == 200, completed.text
    assert set(completed.json()) == {"recovery_codes"}
    ordinary = auth_header(session_token_in(completed))
    assert (await client.get("/hubs", headers=ordinary)).status_code == 200
    assert (await me(client, ordinary)).json()["set_up_due"] is False
    assert (await me(client, set_up_session)).status_code == 401
    [row] = await sessions_of(client, nina)
    assert row.for_set_up_only is False


async def test_completing_set_up_in_an_ordinary_session_keeps_it_and_sets_no_cookie(client):
    header = await signed_in(client, await add_user(client, "nina@example.com"))
    async with from_elsewhere(client) as someone:
        begun = await someone.post("/auth/authenticator/set-up", json={"password": PASSWORD}, headers=header)

    completed = await complete_set_up(client, header, code_of(client, begun.json()["secret"]))

    assert completed.status_code == 200, completed.text
    assert session_cookie_in(completed) is None
    assert (await me(client, header)).status_code == 200


async def test_accepting_an_invitation_sets_the_cookie_of_a_working_session(client, mailer):
    root = await signed_in(client, await add_system_administrator(client, "root@example.com"))
    token = await invited(client, root, mailer, "nina@example.com")

    response = await accept(client, token)

    assert response.status_code == 200, response.text
    assert response.json() == {"set_up_due": False}
    session = auth_header(session_token_in(response))
    assert session["Cookie"].split("=", 1)[1] not in response.text
    assert (await me(client, session)).json()["email"] == "nina@example.com"
