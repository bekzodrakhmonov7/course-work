"""The password rule seen through the API, at the places a password is set today."""

import pytest
from httpx import ASGITransport, AsyncClient

from course_work.deps import get_db, get_search_index, get_storage
from course_work.main import create_app
from course_work.models import GlobalRole, User
from course_work.security import create_access_token, hash_password
from tests.fakes import FakeStorageService, make_search_index

GOOD_PASSWORD = "river-stone-lantern"

# A password that breaks each requirement, for Maria Petrova <maria.petrova@example.com>.
REFUSED_PASSWORDS = [
    ("kvkvkvkvkvk", "too_short", "The password must be at least 12 characters long"),
    ("kv" * 64 + "k", "too_long", "The password must be at most 128 characters long"),
    ("QwertyUiop123", "unsafe", "The password is on the list of unsafe passwords"),
    ("river-MARIA.petrova-stone", "contains_email", "The password must not contain your email address"),
    ("river-maria PETROVA-stone", "contains_name", "The password must not contain your name"),
]


@pytest.fixture
async def client(sessions):
    async def override_get_db():
        async with sessions() as session:
            yield session

    storage = FakeStorageService()
    search_index = make_search_index(sessions, storage=storage)
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_search_index] = lambda: search_index
    app.dependency_overrides[get_storage] = lambda: storage
    app.state.limiter.reset()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client


async def system_administrator_header(sessions) -> dict[str, str]:
    async with sessions() as session:
        user = User(email="root@example.com", password_hash="x", full_name="Root", role=GlobalRole.admin)
        session.add(user)
        await session.commit()
        return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def maria(password: str) -> dict[str, str]:
    return {"email": "Maria.Petrova@example.com", "password": password, "full_name": "Maria Petrova"}


@pytest.mark.parametrize("password, requirement, message", REFUSED_PASSWORDS)
async def test_registration_refuses_a_password_that_breaks_the_rule_and_names_the_requirement(
    client: AsyncClient, password, requirement, message
):
    response = await client.post("/auth/register", json=maria(password))

    assert response.status_code == 422, response.text
    assert response.json() == {"detail": message, "code": "password_refused", "requirement": requirement}


@pytest.mark.parametrize("password", ["kvkvkvkvkvkv", "kv" * 64, "plainlowercaseletters"])
async def test_registration_accepts_12_and_128_characters_and_lowercase_letters_only(client: AsyncClient, password):
    response = await client.post("/auth/register", json=maria(password))

    assert response.status_code == 201, response.text
    signed_in = await client.post(
        "/auth/token", data={"username": "maria.petrova@example.com", "password": password}
    )
    assert signed_in.status_code == 200, signed_in.text


async def test_a_refused_password_creates_no_user(client: AsyncClient):
    refused = await client.post("/auth/register", json=maria("kvkvkvkvkvk"))
    assert refused.status_code == 422, refused.text

    # Nobody was stored, so the next registrant is still the first one.
    accepted = await client.post("/auth/register", json=maria(GOOD_PASSWORD))
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["role"] == "admin"


@pytest.mark.parametrize("password, requirement, message", REFUSED_PASSWORDS)
async def test_a_system_administrator_cannot_create_a_user_with_a_password_that_breaks_the_rule(
    client: AsyncClient, sessions, password, requirement, message
):
    headers = await system_administrator_header(sessions)

    response = await client.post("/users", headers=headers, json=maria(password))

    assert response.status_code == 422, response.text
    assert response.json() == {"detail": message, "code": "password_refused", "requirement": requirement}
    users = await client.get("/users", headers=headers)
    assert [user["email"] for user in users.json()] == ["root@example.com"]


async def test_a_system_administrator_creates_a_user_with_a_password_that_meets_the_rule(
    client: AsyncClient, sessions
):
    headers = await system_administrator_header(sessions)

    response = await client.post("/users", headers=headers, json=maria(GOOD_PASSWORD))

    assert response.status_code == 201, response.text


async def test_the_rule_is_checked_against_the_new_user_not_the_system_administrator(client: AsyncClient, sessions):
    headers = await system_administrator_header(sessions)

    # "root" is the system administrator's own name and address, not the new user's.
    response = await client.post("/users", headers=headers, json=maria("river-root-lantern"))

    assert response.status_code == 201, response.text


async def test_an_existing_user_whose_password_does_not_meet_the_rule_still_signs_in(client: AsyncClient, sessions):
    async with sessions() as session:
        session.add(User(email="old@example.com", password_hash=hash_password("old"), full_name="old"))
        await session.commit()

    response = await client.post("/auth/token", data={"username": "old@example.com", "password": "old"})

    assert response.status_code == 200, response.text
    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {response.json()['access_token']}"})
    assert me.json()["email"] == "old@example.com"
