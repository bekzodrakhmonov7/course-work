"""A signed-in user changes their own password."""

import pytest
from httpx import ASGITransport, AsyncClient

from course_work.deps import get_db, get_search_index, get_storage
from course_work.main import create_app
from course_work.models import GlobalRole, User
from course_work.security import create_access_token, hash_password
from tests.fakes import FakeStorageService, make_search_index

OLD_PASSWORD = "river-stone-lantern"
NEW_PASSWORD = "copper-window-harvest"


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


async def signed_in(sessions, email: str, *, name: str | None = None, role: GlobalRole = GlobalRole.user):
    """Stores a user whose password is OLD_PASSWORD and returns the header of a session of theirs."""
    async with sessions() as session:
        user = User(email=email, password_hash=hash_password(OLD_PASSWORD), full_name=name, role=role)
        session.add(user)
        await session.commit()
        return {"Authorization": f"Bearer {create_access_token(user.id)}"}


async def sign_in(client: AsyncClient, email: str, password: str):
    return await client.post("/auth/token", data={"username": email, "password": password})


async def test_after_a_change_the_new_password_signs_in_and_the_old_one_does_not(client: AsyncClient, sessions):
    header = await signed_in(sessions, "maria.petrova@example.com", name="Maria Petrova")

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    assert response.status_code == 204, response.text
    assert (await sign_in(client, "maria.petrova@example.com", NEW_PASSWORD)).status_code == 200
    assert (await sign_in(client, "maria.petrova@example.com", OLD_PASSWORD)).status_code == 401


async def test_a_system_administrator_changes_their_own_password_the_same_way(client: AsyncClient, sessions):
    header = await signed_in(sessions, "root@example.com", role=GlobalRole.admin)

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    assert response.status_code == 204, response.text
    assert (await sign_in(client, "root@example.com", NEW_PASSWORD)).status_code == 200


async def test_the_session_that_changed_the_password_keeps_working(client: AsyncClient, sessions):
    header = await signed_in(sessions, "maria.petrova@example.com")

    await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD}, headers=header
    )

    me = await client.get("/auth/me", headers=header)
    assert me.status_code == 200
    assert me.json()["email"] == "maria.petrova@example.com"


async def test_a_wrong_current_password_is_refused_and_nothing_changes(client: AsyncClient, sessions):
    header = await signed_in(sessions, "maria.petrova@example.com")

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
    client: AsyncClient, sessions, new_password, requirement, message
):
    header = await signed_in(sessions, "maria.petrova@example.com", name="Maria Petrova")

    response = await client.post(
        "/auth/password", json={"current_password": OLD_PASSWORD, "new_password": new_password}, headers=header
    )

    assert response.status_code == 422, response.text
    assert response.json() == {"detail": message, "code": "password_refused", "requirement": requirement}
    assert (await sign_in(client, "maria.petrova@example.com", OLD_PASSWORD)).status_code == 200


async def test_a_wrong_current_password_is_reported_before_the_new_password_is_judged(client: AsyncClient, sessions):
    header = await signed_in(sessions, "maria.petrova@example.com")

    response = await client.post(
        "/auth/password", json={"current_password": "not-the-current-one", "new_password": "short"}, headers=header
    )

    assert response.status_code == 400, response.text


async def test_the_password_changed_is_always_the_signed_in_users_own(client: AsyncClient, sessions):
    maria = await signed_in(sessions, "maria.petrova@example.com")
    await signed_in(sessions, "ivan@example.com")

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
