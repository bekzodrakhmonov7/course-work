"""The invited person accepts an invitation, over the HTTP API with a recording mailer and a clock the test moves."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from course_work.deps import get_db, get_mailer, get_now
from course_work.main import create_app
from course_work.models import GlobalRole, Invitation, InvitationStatus, User
from course_work.security import create_access_token
from tests.fakes import RecordingMailer

PASSWORD = "long-secure-password"

# What every refused link is answered with, whatever made it unusable.
NOT_VALID = {
    "detail": "This invitation is no longer valid. Ask a system administrator for a new one",
    "code": "invitation_not_valid",
}


class MovableClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 17, 9, 30, tzinfo=UTC)

    def pass_(self, **delta) -> None:
        self.now += timedelta(**delta)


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


async def add_user(sessions, email: str, *, role: GlobalRole = GlobalRole.user, is_active: bool = True) -> User:
    async with sessions() as session:
        user = User(email=email, password_hash="x", full_name=email.split("@")[0], role=role, is_active=is_active)
        session.add(user)
        await session.commit()
        return user


@pytest.fixture
async def root(sessions) -> dict[str, str]:
    """The headers of a signed-in system administrator."""
    user = await add_user(sessions, "root@example.com", role=GlobalRole.admin)
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


async def invited(client: AsyncClient, root: dict[str, str], mailer: RecordingMailer, email: str, **extra) -> str:
    """Invite `email` and return the token of the link the email carries."""
    response = await client.post("/invitations", headers=root, json={"email": email, **extra})
    assert response.status_code == 201, response.text
    return mailer.sent[-1].text.split("token=")[1].split()[0]


async def accept(client: AsyncClient, token: str, *, full_name: str = "Nina Novak", password: str = PASSWORD):
    return await client.post(
        "/invitations/accept", json={"token": token, "full_name": full_name, "password": password}
    )


async def test_accepting_makes_an_active_user_with_the_invited_address_and_global_role_and_signs_them_in(
    client, root, mailer
):
    token = await invited(client, root, mailer, "Nina@Example.com", role="admin")

    response = await accept(client, token, full_name="  Nina Novak ")

    assert response.status_code == 200, response.text
    assert response.json()["token_type"] == "bearer"
    session = {"Authorization": f"Bearer {response.json()['access_token']}"}
    me = (await client.get("/auth/me", headers=session)).json()
    assert (me["email"], me["full_name"], me["role"], me["is_active"]) == (
        "nina@example.com",
        "Nina Novak",
        "admin",
        True,
    )
    # The password they chose is theirs: the sign-in page takes it.
    signed_in = await client.post("/auth/token", data={"username": "nina@example.com", "password": PASSWORD})
    assert signed_in.status_code == 200, signed_in.text


async def test_the_accepted_invitation_is_no_longer_pending(client, root, mailer, sessions):
    token = await invited(client, root, mailer, "nina@example.com")

    await accept(client, token)

    async with sessions() as session:
        assert (await session.scalar(select(Invitation))).status == InvitationStatus.accepted


async def test_a_link_works_once(client, root, mailer):
    token = await invited(client, root, mailer, "nina@example.com")
    assert (await accept(client, token)).status_code == 200

    again = await accept(client, token, full_name="Somebody Else", password="another-long-password")

    assert again.status_code == 410
    assert again.json() == NOT_VALID
    users = (await client.get("/users", headers=root)).json()
    assert sorted(user["email"] for user in users) == ["nina@example.com", "root@example.com"]


async def test_a_link_works_for_72_hours_and_no_longer(client, root, mailer, clock):
    in_time = await invited(client, root, mailer, "early@example.com")
    too_late = await invited(client, root, mailer, "late@example.com")

    clock.pass_(hours=71, minutes=59)
    assert (await accept(client, in_time)).status_code == 200
    clock.pass_(minutes=1)
    refused = await accept(client, too_late)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID


async def test_an_unknown_a_used_and_an_expired_link_get_the_same_answer(client, root, mailer, clock):
    used = await invited(client, root, mailer, "used@example.com")
    await accept(client, used)
    expired = await invited(client, root, mailer, "expired@example.com")
    clock.pass_(hours=73)

    answers = [await accept(client, token) for token in ("no-such-token", used, expired)]

    assert [answer.status_code for answer in answers] == [410, 410, 410]
    assert [answer.json() for answer in answers] == [NOT_VALID, NOT_VALID, NOT_VALID]
    assert len({answer.content for answer in answers}) == 1


async def test_an_invitation_that_is_not_pending_is_refused(client, root, mailer, sessions):
    token = await invited(client, root, mailer, "nina@example.com")
    async with sessions() as session:
        (await session.scalar(select(Invitation))).status = InvitationStatus.revoked
        await session.commit()

    response = await accept(client, token)

    assert response.status_code == 410
    assert response.json() == NOT_VALID


@pytest.mark.parametrize("is_active", [True, False])
async def test_when_a_user_has_the_address_by_now_the_answer_is_the_same_no_longer_valid(
    client, root, mailer, sessions, is_active
):
    token = await invited(client, root, mailer, "nina@example.com")
    await add_user(sessions, "nina@example.com", is_active=is_active)

    response = await accept(client, token)

    assert response.status_code == 410
    assert response.json() == NOT_VALID


# The address invited is nina.novak@example.com and the name entered is Nina Novak.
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
    client, root, mailer, sessions, password, requirement, sentence
):
    token = await invited(client, root, mailer, "nina.novak@example.com")

    refused = await accept(client, token, password=password)

    assert refused.status_code == 422
    assert refused.json() == {"detail": sentence, "code": "password_refused", "requirement": requirement}
    async with sessions() as session:
        assert (await session.scalar(select(Invitation))).status == InvitationStatus.pending
        assert await session.scalar(select(User).where(User.email == "nina.novak@example.com")) is None
    assert (await accept(client, token)).status_code == 200


@pytest.mark.parametrize("password", ["kvkvkvkvkvkv", "kv" * 64, "plainlowercaseletters"])
async def test_a_password_of_12_or_128_characters_or_of_lowercase_letters_only_is_accepted(
    client, root, mailer, password
):
    token = await invited(client, root, mailer, "nina.novak@example.com")

    assert (await accept(client, token, password=password)).status_code == 200
    signed_in = await client.post("/auth/token", data={"username": "nina.novak@example.com", "password": password})
    assert signed_in.status_code == 200, signed_in.text


async def test_the_rule_is_checked_against_the_invited_person_not_the_sender(client, root, mailer):
    token = await invited(client, root, mailer, "nina.novak@example.com")

    # "root" is the inviting system administrator's name and address, not the invited person's.
    assert (await accept(client, token, password="river-root-lantern")).status_code == 200


async def test_a_name_is_required(client, root, mailer):
    token = await invited(client, root, mailer, "nina@example.com")

    response = await accept(client, token, full_name="   ")

    assert response.status_code == 422
    assert (await accept(client, token)).status_code == 200


async def test_accepting_is_rate_limited_like_sign_in(client):
    answers = [(await accept(client, "no-such-token")).status_code for _ in range(6)]

    assert answers == [410, 410, 410, 410, 410, 429]


async def test_accepting_ignores_whoever_is_signed_in(client, root, mailer):
    token = await invited(client, root, mailer, "nina@example.com")

    response = await client.post(
        "/invitations/accept",
        headers=root,
        json={"token": token, "full_name": "Nina Novak", "password": PASSWORD},
    )

    assert response.status_code == 200, response.text
    session = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert (await client.get("/auth/me", headers=session)).json()["email"] == "nina@example.com"
