"""A user who forgot their password resets it by email, over the HTTP API with a recording mailer and a clock the test moves."""

import hashlib

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from course_work.deps import get_db, get_mailer, get_now
from course_work.main import create_app
from course_work.models import PasswordReset, User
from course_work.security import hash_password
from tests.fakes import MovableClock, RecordingMailer

OLD_PASSWORD = "the-forgotten-password"
NEW_PASSWORD = "long-secure-password"

# What every refused link is answered with, whatever made it unusable.
NOT_VALID = {"detail": "This reset link is no longer valid. Ask for a new one", "code": "reset_link_not_valid"}


@pytest.fixture
def mailer():
    return RecordingMailer()


@pytest.fixture
def clock():
    return MovableClock()


@pytest.fixture
async def client(sessions, mailer, clock):
    async def override_get_db():
        async with sessions() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_mailer] = lambda: mailer
    app.dependency_overrides[get_now] = lambda: lambda: clock.now
    app.state.limiter.reset()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client


async def add_user(sessions, email: str, *, full_name: str = "Nina Novak", is_active: bool = True) -> User:
    async with sessions() as session:
        user = User(email=email, password_hash=hash_password(OLD_PASSWORD), full_name=full_name, is_active=is_active)
        session.add(user)
        await session.commit()
        return user


async def ask(client: AsyncClient, email: str):
    return await client.post("/auth/password-reset", json={"email": email})


async def asked(client: AsyncClient, mailer: RecordingMailer, email: str) -> str:
    """Ask for a reset link for `email` and return the token of the link the email carries."""
    before = len(mailer.sent)
    assert (await ask(client, email)).status_code == 204
    assert len(mailer.sent) == before + 1
    return mailer.sent[-1].text.split("token=")[1].split()[0]


async def reset(client: AsyncClient, token: str, password: str = NEW_PASSWORD):
    return await client.post("/auth/password-reset/confirm", json={"token": token, "password": password})


async def sign_in(client: AsyncClient, email: str, password: str):
    return await client.post("/auth/token", data={"username": email, "password": password})


async def test_an_active_user_is_emailed_a_link_on_the_wikis_public_address_that_says_when_it_expires(
    client, sessions, mailer
):
    await add_user(sessions, "nina@example.com")

    response = await ask(client, "Nina@Example.com")

    assert response.status_code == 204
    assert response.content == b""
    [email] = mailer.sent
    assert email.to == "nina@example.com"
    assert "https://wiki.example.test/reset-password?token=" in email.text
    assert "https://wiki.example.test/reset-password?token=" in email.html
    # The clock stands at 17 November 2026, 09:30 UTC; a reset link lives one hour.
    assert "17 November 2026, 10:30 UTC" in email.text
    assert "17 November 2026, 10:30 UTC" in email.html


async def test_the_answer_is_the_same_for_an_active_users_a_deactivated_users_and_an_unknown_address(
    client, sessions, mailer
):
    await add_user(sessions, "active@example.com")
    await add_user(sessions, "deactivated@example.com", is_active=False)

    answers = [
        await ask(client, address)
        for address in ("active@example.com", "deactivated@example.com", "nobody@example.com")
    ]

    assert [answer.status_code for answer in answers] == [204, 204, 204]
    assert [answer.content for answer in answers] == [b"", b"", b""]
    # Only the active user was sent anything.
    assert [email.to for email in mailer.sent] == ["active@example.com"]


async def test_the_answer_does_not_depend_on_the_email_being_sent(client, sessions, mailer):
    await add_user(sessions, "nina@example.com")
    mailer.fail = True

    response = await ask(client, "nina@example.com")

    assert response.status_code == 204
    assert response.content == b""


async def test_using_the_link_sets_the_new_password_and_signs_the_person_in(client, sessions, mailer):
    await add_user(sessions, "nina@example.com")
    token = await asked(client, mailer, "nina@example.com")

    response = await reset(client, token)

    assert response.status_code == 200, response.text
    assert response.json()["token_type"] == "bearer"
    session = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert (await client.get("/auth/me", headers=session)).json()["email"] == "nina@example.com"
    assert (await sign_in(client, "nina@example.com", NEW_PASSWORD)).status_code == 200
    assert (await sign_in(client, "nina@example.com", OLD_PASSWORD)).status_code == 401


async def test_a_link_works_once(client, sessions, mailer):
    await add_user(sessions, "nina@example.com")
    token = await asked(client, mailer, "nina@example.com")
    assert (await reset(client, token)).status_code == 200

    again = await reset(client, token, "another-long-password")

    assert again.status_code == 410
    assert again.json() == NOT_VALID
    assert (await sign_in(client, "nina@example.com", "another-long-password")).status_code == 401
    assert (await sign_in(client, "nina@example.com", NEW_PASSWORD)).status_code == 200


async def test_a_link_works_for_one_hour_and_no_longer(client, sessions, mailer, clock):
    await add_user(sessions, "early@example.com")
    await add_user(sessions, "late@example.com")
    in_time = await asked(client, mailer, "early@example.com")
    too_late = await asked(client, mailer, "late@example.com")

    clock.pass_(minutes=59)
    assert (await reset(client, in_time)).status_code == 200
    clock.pass_(minutes=1)
    refused = await reset(client, too_late)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    assert (await sign_in(client, "late@example.com", OLD_PASSWORD)).status_code == 200


async def test_asking_again_makes_the_earlier_link_invalid(client, sessions, mailer):
    await add_user(sessions, "nina@example.com")
    first = await asked(client, mailer, "nina@example.com")
    second = await asked(client, mailer, "nina@example.com")

    refused = await reset(client, first)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    assert (await reset(client, second)).status_code == 200


async def test_an_unknown_a_used_and_an_expired_link_get_the_same_answer(client, sessions, mailer, clock):
    await add_user(sessions, "used@example.com")
    await add_user(sessions, "expired@example.com")
    used = await asked(client, mailer, "used@example.com")
    await reset(client, used)
    expired = await asked(client, mailer, "expired@example.com")
    clock.pass_(hours=2)

    answers = [await reset(client, token) for token in ("no-such-token", used, expired)]

    assert [answer.status_code for answer in answers] == [410, 410, 410]
    assert [answer.json() for answer in answers] == [NOT_VALID, NOT_VALID, NOT_VALID]
    assert len({answer.content for answer in answers}) == 1


# The user is nina.novak@example.com, named Nina Novak.
@pytest.mark.parametrize(
    ("password", "requirement", "sentence"),
    [
        ("short-one", "too_short", "The password must be at least 12 characters long"),
        ("p" * 129, "too_long", "The password must be at most 128 characters long"),
        ("password1234", "unsafe", "The password is on the list of unsafe passwords"),
        ("a-NINA.novak-secret", "contains_email", "The password must not contain your email address"),
        ("the-nina NOVAK-secret", "contains_name", "The password must not contain your name"),
    ],
)
async def test_a_password_the_rule_refuses_is_refused_with_the_reason_and_the_link_still_works(
    client, sessions, mailer, password, requirement, sentence
):
    await add_user(sessions, "nina.novak@example.com")
    token = await asked(client, mailer, "nina.novak@example.com")

    refused = await reset(client, token, password)

    assert refused.status_code == 422
    assert refused.json() == {"detail": sentence, "code": "password_refused", "requirement": requirement}
    assert (await sign_in(client, "nina.novak@example.com", OLD_PASSWORD)).status_code == 200
    assert (await reset(client, token)).status_code == 200


async def test_a_user_deactivated_after_the_email_was_sent_cannot_use_the_link(client, sessions, mailer):
    user = await add_user(sessions, "nina@example.com")
    token = await asked(client, mailer, "nina@example.com")
    async with sessions() as session:
        (await session.get(User, user.id)).is_active = False
        await session.commit()

    refused = await reset(client, token)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    # The password is as it was: reactivated, the user signs in with the old one.
    async with sessions() as session:
        (await session.get(User, user.id)).is_active = True
        await session.commit()
    assert (await sign_in(client, "nina@example.com", NEW_PASSWORD)).status_code == 401
    assert (await sign_in(client, "nina@example.com", OLD_PASSWORD)).status_code == 200


async def test_asking_for_a_reset_is_rate_limited_like_sign_in(client):
    answers = [(await ask(client, "nobody@example.com")).status_code for _ in range(6)]

    assert answers == [204, 204, 204, 204, 204, 429]


async def test_using_a_link_is_rate_limited_like_sign_in(client):
    answers = [(await reset(client, "no-such-token")).status_code for _ in range(6)]

    assert answers == [410, 410, 410, 410, 410, 429]


async def test_only_a_hash_of_the_token_is_stored(client, sessions, mailer):
    await add_user(sessions, "nina@example.com")
    token = await asked(client, mailer, "nina@example.com")

    async with sessions() as session:
        [stored] = (await session.scalars(select(PasswordReset))).all()

    assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()
