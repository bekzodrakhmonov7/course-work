"""A request that changes data is taken only from the wiki's own pages (docs/adr/0020).

With the session in a cookie, a page of another site could make the browser send a request on the user's behalf:
POST, PUT, PATCH and DELETE are refused unless their `Origin`, or their `Referer` when there is no `Origin`, is the
wiki's own.
"""

from itertools import count

from httpx import ASGITransport, AsyncClient

from course_work.config import get_settings
from tests.api import (
    PASSWORD,
    WikiClient,
    add_system_administrator,
    add_user,
    session_cookie_in,
    signed_in,
)
from tests.sign_in_sessions import sessions_of

OWN = get_settings().public_url
FOREIGN = "https://evil.example.com"
FOREIGN_ORIGIN = {
    "detail": "Requests that change data are taken only from the wiki's own pages",
    "code": "foreign_origin",
}
NEW_PASSWORD = "copper-window-harvest"

_addresses = count(1)


def browser(client: WikiClient) -> AsyncClient:
    """A client that sends no `Origin` of its own, from a client address nobody used before."""
    high, low = divmod(next(_addresses), 256)
    transport = ASGITransport(app=client.app, client=(f"172.16.{high}.{low}", 50000))
    return AsyncClient(transport=transport, base_url="http://test")


async def change_password(client: WikiClient, session: dict, **headers):
    async with browser(client) as someone:
        return await someone.post(
            "/auth/password",
            json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
            headers={**session, **headers},
        )


async def password_is(client: WikiClient, email: str, password: str) -> bool:
    async with browser(client) as someone:
        response = await someone.post(
            "/auth/token", data={"username": email, "password": password}, headers={"Origin": OWN}
        )
    return response.status_code == 200


async def test_a_request_with_the_wikis_origin_is_taken(client):
    session = await signed_in(client, await add_user(client, "nina@example.com"))

    response = await change_password(client, session, Origin=OWN)

    assert response.status_code == 204, response.text


async def test_a_request_with_a_foreign_origin_is_refused_and_changes_nothing(client):
    nina = await add_user(client, "nina@example.com")
    session = await signed_in(client, nina)

    response = await change_password(client, session, Origin=FOREIGN)

    assert response.status_code == 403, response.text
    assert response.json() == FOREIGN_ORIGIN
    assert await password_is(client, "nina@example.com", PASSWORD)
    assert (await client.get("/auth/me", headers=session)).status_code == 200


async def test_a_request_with_neither_origin_nor_referer_is_refused(client):
    session = await signed_in(client, await add_user(client, "nina@example.com"))

    response = await change_password(client, session)

    assert response.status_code == 403, response.text
    assert response.json() == FOREIGN_ORIGIN
    assert await password_is(client, "nina@example.com", PASSWORD)


async def test_without_origin_a_referer_on_the_wikis_own_pages_is_taken_and_one_elsewhere_is_not(client):
    session = await signed_in(client, await add_user(client, "nina@example.com"))

    foreign = await change_password(client, session, Referer=f"{FOREIGN}/attack.html")
    assert foreign.status_code == 403, foreign.text
    assert foreign.json() == FOREIGN_ORIGIN

    own = await change_password(client, session, Referer=f"{OWN}/settings/password?x=1")
    assert own.status_code == 204, own.text


async def test_an_origin_that_only_looks_like_the_wikis_is_refused(client):
    session = await signed_in(client, await add_user(client, "nina@example.com"))

    for origin in (f"{OWN}.evil.example.com", OWN.replace("https://", "http://"), "null"):
        response = await change_password(client, session, Origin=origin)
        assert response.status_code == 403, (origin, response.text)


async def test_reading_is_not_refused_whatever_the_origin(client):
    session = await signed_in(client, await add_user(client, "nina@example.com"))

    async with browser(client) as someone:
        foreign = await someone.get("/auth/me", headers={**session, "Origin": FOREIGN})
        none = await someone.get("/auth/me", headers=session)

    assert foreign.status_code == 200, foreign.text
    assert none.status_code == 200, none.text


async def test_signing_in_from_a_foreign_page_is_refused_and_opens_no_session(client):
    nina = await add_user(client, "nina@example.com")

    async with browser(client) as someone:
        response = await someone.post(
            "/auth/token", data={"username": "nina@example.com", "password": PASSWORD}, headers={"Origin": FOREIGN}
        )

    assert response.status_code == 403, response.text
    assert response.json() == FOREIGN_ORIGIN
    assert session_cookie_in(response) is None
    assert await sessions_of(client, nina) == []


async def test_wrong_passwords_from_a_foreign_page_do_not_count_towards_a_lockout(client):
    await add_user(client, "nina@example.com")

    for _ in range(6):
        async with browser(client) as someone:
            response = await someone.post(
                "/auth/token",
                data={"username": "nina@example.com", "password": "not-the-password-at-all"},
                headers={"Origin": FOREIGN},
            )
        assert response.status_code == 403, response.text

    assert await password_is(client, "nina@example.com", PASSWORD)


async def test_patch_put_and_delete_from_a_foreign_page_are_refused_and_change_nothing(client):
    root_user = await add_system_administrator(client, "root@example.com")
    root = await signed_in(client, root_user)
    nina = await add_user(client, "nina@example.com")
    invitation = await client.post("/invitations", json={"email": "ivan@example.com"}, headers=root)
    assert invitation.status_code == 201, invitation.text

    async with browser(client) as someone:
        foreign = {**root, "Origin": FOREIGN}
        patched = await someone.patch(f"/users/{nina['id']}", json={"is_active": False}, headers=foreign)
        put = await someone.put("/admin/period-of-restoring", json={"restorable_days": 1}, headers=foreign)
        deleted = await someone.delete(f"/invitations/{invitation.json()['id']}", headers=foreign)

    for response in (patched, put, deleted):
        assert response.status_code == 403, response.text
        assert response.json() == FOREIGN_ORIGIN
    users = {user["email"]: user for user in (await client.get("/users", headers=root)).json()}
    assert users["nina@example.com"]["is_active"] is True
    listed = (await client.get("/invitations", headers=root)).json()
    assert [i["email"] for i in listed] == ["ivan@example.com"]
    before = (await client.get("/admin/period-of-restoring", headers=root)).json()
    assert before["restorable_days"] != 1

    # The same, from the wiki's own pages, is taken.
    async with browser(client) as someone:
        own = {**root, "Origin": OWN}
        assert (await someone.patch(f"/users/{nina['id']}", json={"is_active": False}, headers=own)).status_code == 200
        assert (await someone.delete(f"/invitations/{invitation.json()['id']}", headers=own)).status_code == 204
        assert (await someone.put("/admin/period-of-restoring", json=before, headers=own)).status_code == 200
