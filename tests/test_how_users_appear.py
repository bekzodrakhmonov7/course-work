"""A user appears in two ways only: the first-administrator command, and an accepted invitation."""

import pytest
from httpx import AsyncClient

from course_work.first_system_administrator import create_first_system_administrator
from tests.api import PASSWORD, add_first_system_administrator, auth_header, login, wiki_client

MARIA = {"email": "maria@example.com", "password": "river-stone-lantern", "full_name": "Maria Petrova"}


@pytest.fixture
async def client(sessions):
    async with wiki_client(sessions) as test_client:
        yield test_client


async def test_nobody_registers_on_an_empty_wiki(client: AsyncClient):
    response = await client.post("/auth/register", json=MARIA)

    assert response.status_code == 404, response.text
    # The wiki still has no user: the first one comes from the command.
    signed_in = await client.post(
        "/auth/token", data={"username": MARIA["email"], "password": MARIA["password"]}
    )
    assert signed_in.status_code == 401, signed_in.text


async def test_nobody_registers_on_a_wiki_with_users(client: AsyncClient):
    await add_first_system_administrator(client, "root@example.com")

    response = await client.post("/auth/register", json=MARIA)

    assert response.status_code == 404, response.text


async def test_a_system_administrator_cannot_create_a_user_with_a_password(client: AsyncClient):
    await add_first_system_administrator(client, "root@example.com")
    root = auth_header(await login(client, "root@example.com"))

    response = await client.post("/users", headers=root, json={**MARIA, "role": "user"})

    # The users path still lists users, so the wiki answers that it has nothing to post to.
    assert response.status_code == 405, response.text
    users = await client.get("/users", headers=root)
    assert [user["email"] for user in users.json()] == ["root@example.com"]


async def test_a_fresh_wiki_gets_its_second_user_through_the_command_and_an_invitation(client):
    answers = {"Email address: ": "Olga.Root@example.com", "Name: ": "Olga Root"}
    await create_first_system_administrator(
        client.sessions,
        search_index=client.search_index,
        storage=client.storage,
        ask=answers.__getitem__,
        ask_secret=lambda prompt: PASSWORD,
    )

    # The first system administrator signs in and invites a colleague from the users page.
    olga = auth_header(await login(client, "olga.root@example.com"))
    invited = await client.post("/invitations", headers=olga, json={"email": "nina@example.com"})
    assert invited.status_code == 201, invited.text

    # The colleague opens the link from the one email the wiki sent, and chooses a name and a password.
    [email] = client.mailer.sent
    assert email.to == "nina@example.com"
    token = email.text.split("/accept-invitation?token=")[1].split()[0]
    accepted = await client.post(
        "/invitations/accept",
        json={"token": token, "full_name": "Nina Novak", "password": "river-stone-lantern"},
    )
    assert accepted.status_code == 200, accepted.text

    # Accepting signed them in, and they sign in again with the password they chose.
    me = await client.get("/auth/me", headers=auth_header(accepted.json()["access_token"]))
    assert me.json()["email"] == "nina@example.com"
    assert me.json()["full_name"] == "Nina Novak"
    assert me.json()["role"] == "user"
    again = await login(client, "nina@example.com", "river-stone-lantern")
    assert (await client.get("/auth/me", headers=auth_header(again))).json()["email"] == "nina@example.com"
    users = await client.get("/users", headers=olga)
    assert sorted(user["email"] for user in users.json()) == ["nina@example.com", "olga.root@example.com"]
