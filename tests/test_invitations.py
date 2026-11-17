"""A system administrator sends an invitation, over the HTTP API with a recording mailer."""

import hashlib
import re
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from course_work.deps import get_db, get_mailer, get_now
from course_work.main import create_app
from course_work.models import GlobalRole, Hub, HubMembership, HubRole, Invitation, User
from course_work.security import create_access_token, hash_password
from tests.fakes import RecordingMailer

# The moment every request in these tests happens at.
NOW = datetime(2026, 11, 17, 9, 30, tzinfo=UTC)


@pytest.fixture
def mailer():
    return RecordingMailer()


@pytest.fixture
async def client(sessions, mailer):
    async def override_get_db():
        async with sessions() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_mailer] = lambda: mailer
    app.dependency_overrides[get_now] = lambda: lambda: NOW
    app.state.limiter.reset()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client


async def add_user(sessions, email: str, *, name: str, role: GlobalRole = GlobalRole.user, is_active: bool = True) -> User:
    async with sessions() as session:
        user = User(email=email, password_hash="x", full_name=name, role=role, is_active=is_active)
        session.add(user)
        await session.commit()
        return user


def signed_in(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
async def root(sessions) -> dict[str, str]:
    """The headers of a signed-in system administrator named Root Admin."""
    return signed_in(await add_user(sessions, "root@example.com", name="Root Admin", role=GlobalRole.admin))


async def invite(client: AsyncClient, headers: dict[str, str], email: str, **extra):
    return await client.post("/invitations", headers=headers, json={"email": email, **extra})


async def invitations(sessions) -> list[Invitation]:
    async with sessions() as session:
        return list(await session.scalars(select(Invitation)))


def link_in(text: str) -> str:
    """The one link an email body carries."""
    (link,) = re.findall(r"https?://[^\s\"<]+", text)
    return link


async def test_inviting_an_address_emails_it_one_link_naming_the_sender_and_the_expiry(client, root, mailer):
    response = await invite(client, root, "new@example.com")

    assert response.status_code == 201, response.text
    (email,) = mailer.sent
    assert email.to == "new@example.com"
    assert "Course Work Wiki" in email.subject
    link = link_in(email.text)
    # The wiki's public address is fixed for tests in conftest.py.
    assert link.startswith("https://wiki.example.test/accept-invitation?token=")
    for body in (email.text, email.html):
        assert "Course Work Wiki" in body
        assert "Root Admin" in body
        # 72 hours after NOW.
        assert "20 November 2026, 09:30 UTC" in body
    assert link in email.html.replace("&amp;", "&")


async def test_the_answer_holds_neither_the_link_nor_its_token_and_the_database_only_a_hash(
    client, root, mailer, sessions
):
    response = await invite(client, root, "new@example.com")

    token = link_in(mailer.sent[0].text).split("token=")[1]
    assert len(token) >= 32
    assert token not in response.text
    assert set(response.json()) == {"id", "email", "role", "status", "expires_at", "created_at"}
    (invitation,) = await invitations(sessions)
    assert invitation.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert invitation.expires_at == NOW + timedelta(hours=72)
    async with sessions() as session:
        stored = (
            await session.execute(select(Invitation.__table__))
        ).mappings().one()
    assert token not in "".join(str(value) for value in stored.values())


async def test_the_global_role_is_user_unless_the_system_administrator_chooses_admin(client, root, sessions):
    plain = await invite(client, root, "plain@example.com")
    chosen = await invite(client, root, "peer@example.com", role="admin")

    assert plain.json()["role"] == "user"
    assert chosen.status_code == 201, chosen.text
    assert chosen.json()["role"] == "admin"


async def test_a_user_with_the_global_role_user_cannot_invite(client, sessions, mailer):
    user = await add_user(sessions, "plain@example.com", name="Plain")

    response = await invite(client, signed_in(user), "new@example.com")

    assert response.status_code == 403
    assert mailer.sent == []
    assert await invitations(sessions) == []


async def test_a_hub_administrator_who_is_not_a_system_administrator_cannot_invite(client, sessions, mailer):
    user = await add_user(sessions, "hubadmin@example.com", name="Hub Admin")
    async with sessions() as session:
        hub = Hub(name="Hub")
        session.add(hub)
        await session.flush()
        session.add(HubMembership(hub_id=hub.id, user_id=user.id, role=HubRole.admin))
        await session.commit()

    response = await invite(client, signed_in(user), "new@example.com")

    assert response.status_code == 403
    assert mailer.sent == []
    assert await invitations(sessions) == []


async def test_when_the_email_cannot_be_sent_no_invitation_exists_and_the_answer_says_so(
    client, root, mailer, sessions
):
    mailer.fail = True

    response = await invite(client, root, "new@example.com")

    assert response.status_code == 502
    assert response.json()["detail"] == "The invitation email could not be sent, so nobody was invited"
    assert await invitations(sessions) == []
    # Nothing is left in the way: once mail works the same address can be invited.
    mailer.fail = False
    assert (await invite(client, root, "new@example.com")).status_code == 201


async def test_the_address_of_an_active_user_is_refused_because_the_user_exists(client, root, mailer, sessions):
    await add_user(sessions, "ann@example.com", name="Ann")

    response = await invite(client, root, "Ann@Example.com")

    assert response.status_code == 409
    assert response.json()["detail"] == "A user with this email address already exists"
    assert mailer.sent == []
    assert await invitations(sessions) == []


async def test_the_address_of_a_deactivated_user_is_refused_with_an_answer_that_names_the_user(
    client, root, mailer, sessions
):
    gone = await add_user(sessions, "gone@example.com", name="Gone Person", is_active=False)

    response = await invite(client, root, "Gone@Example.com")

    assert response.status_code == 409
    assert response.json() == {
        "detail": "A deactivated user has this email address",
        "code": "user_deactivated",
        "user": {"id": str(gone.id), "email": "gone@example.com", "full_name": "Gone Person"},
    }
    assert mailer.sent == []
    assert await invitations(sessions) == []


async def test_the_refusal_for_an_active_user_carries_no_code_and_no_user(client, root, sessions):
    await add_user(sessions, "ann@example.com", name="Ann")

    response = await invite(client, root, "ann@example.com")

    assert response.json() == {"detail": "A user with this email address already exists"}


async def test_a_reactivated_user_has_the_password_global_role_and_hub_memberships_they_had(
    client, root, mailer, sessions
):
    async with sessions() as session:
        gone = User(
            email="gone@example.com",
            password_hash=hash_password("the-password-they-had"),
            full_name="Gone Person",
            role=GlobalRole.admin,
            is_active=False,
        )
        hub = Hub(name="Hub")
        session.add_all([gone, hub])
        await session.flush()
        session.add(HubMembership(hub_id=hub.id, user_id=gone.id, role=HubRole.editor))
        await session.commit()
        hub_id = hub.id
    refusal = (await invite(client, root, "gone@example.com")).json()

    # The users page reactivates through the existing update of the active state.
    reactivated = await client.patch(f"/users/{refusal['user']['id']}", headers=root, json={"is_active": True})

    assert reactivated.status_code == 200, reactivated.text
    sign_in = await client.post(
        "/auth/token", data={"username": "gone@example.com", "password": "the-password-they-had"}
    )
    assert sign_in.status_code == 200, sign_in.text
    headers = {"Authorization": f"Bearer {sign_in.json()['access_token']}"}
    assert (await client.get("/auth/me", headers=headers)).json()["role"] == "admin"
    members = (await client.get(f"/hubs/{hub_id}/members", headers=root)).json()
    assert [(member["user_id"], member["role"]) for member in members] == [(refusal["user"]["id"], "editor")]
    assert mailer.sent == []
    assert await invitations(sessions) == []


async def test_a_deactivated_user_left_alone_stays_deactivated_and_nothing_is_created(client, root, mailer, sessions):
    gone = await add_user(sessions, "gone@example.com", name="Gone Person", is_active=False)

    await invite(client, root, "gone@example.com")

    async with sessions() as session:
        assert (await session.get(User, gone.id)).is_active is False
    assert mailer.sent == []
    assert await invitations(sessions) == []


async def test_an_address_that_has_an_invitation_is_refused_whatever_its_letter_case(client, root, mailer, sessions):
    assert (await invite(client, root, "New@Example.com")).status_code == 201

    response = await invite(client, root, "new@EXAMPLE.com")

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "This email address already has an invitation. Send it again instead of inviting anew"
    )
    assert [email.to for email in mailer.sent] == ["new@example.com"]
    assert [invitation.email for invitation in await invitations(sessions)] == ["new@example.com"]


async def test_an_expired_invitation_still_holds_its_address(client, root, mailer, sessions):
    await invite(client, root, "new@example.com")
    async with sessions() as session:
        invitation = await session.scalar(select(Invitation))
        invitation.expires_at = NOW - timedelta(hours=1)
        await session.commit()

    response = await invite(client, root, "new@example.com")

    assert response.status_code == 409
    assert len(mailer.sent) == 1


async def test_the_database_refuses_a_second_pending_invitation_for_an_address(sessions):
    def pending(token_hash: str) -> Invitation:
        return Invitation(
            email="new@example.com", token_hash=token_hash, expires_at=NOW + timedelta(hours=72)
        )

    async with sessions() as session:
        session.add(pending("a" * 64))
        await session.commit()
        session.add(pending("b" * 64))
        with pytest.raises(IntegrityError, match="uq_invitations_pending_email"):
            await session.commit()


async def test_an_invited_address_is_not_a_user(client, root, sessions):
    await invite(client, root, "new@example.com")

    users = await client.get("/users", headers=root)

    # Hub members are picked from the users, by id: an address with no user cannot be added to a hub.
    assert [user["email"] for user in users.json()] == ["root@example.com"]
    async with sessions() as session:
        assert await session.scalar(select(User).where(User.email == "new@example.com")) is None
