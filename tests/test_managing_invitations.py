"""System administrators list, send again and revoke invitations, over the HTTP API."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from course_work.deps import get_db, get_mailer, get_now
from course_work.main import create_app
from course_work.models import GlobalRole, Hub, HubMembership, HubRole, User
from course_work.security import create_access_token
from tests.fakes import RecordingMailer

PASSWORD = "long-secure-password"

# The moment the tests start at; a test moves the clock on from here.
START = datetime(2026, 11, 17, 9, 30, tzinfo=UTC)

# What every refused link is answered with, whatever made it unusable.
NOT_VALID = {
    "detail": "This invitation is no longer valid. Ask a system administrator for a new one",
    "code": "invitation_not_valid",
}

ALREADY_INVITED = "This email address already has an invitation. Send it again instead of inviting anew"


class MovableClock:
    def __init__(self) -> None:
        self.now = START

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


async def add_user(sessions, email: str, *, name: str, role: GlobalRole = GlobalRole.user) -> User:
    async with sessions() as session:
        user = User(email=email, password_hash="x", full_name=name, role=role)
        session.add(user)
        await session.commit()
        return user


def signed_in(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
async def root_user(sessions) -> User:
    return await add_user(sessions, "root@example.com", name="Root Admin", role=GlobalRole.admin)


@pytest.fixture
def root(root_user) -> dict[str, str]:
    """The headers of a signed-in system administrator named Root Admin."""
    return signed_in(root_user)


def token_in(email) -> str:
    """The token of the link an invitation email carries."""
    return email.text.split("token=")[1].split()[0]


async def invited(client: AsyncClient, headers: dict[str, str], mailer: RecordingMailer, email: str, **extra):
    """Invite `email`; returns the invitation's id and the token of the emailed link."""
    response = await client.post("/invitations", headers=headers, json={"email": email, **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"], token_in(mailer.sent[-1])


async def accept(client: AsyncClient, token: str):
    return await client.post(
        "/invitations/accept", json={"token": token, "full_name": "Nina Novak", "password": PASSWORD}
    )


async def listed(client: AsyncClient, headers: dict[str, str]) -> list[dict]:
    response = await client.get("/invitations", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def resend(client: AsyncClient, headers: dict[str, str], invitation_id: str):
    return await client.post(f"/invitations/{invitation_id}/resend", headers=headers)


async def revoke(client: AsyncClient, headers: dict[str, str], invitation_id: str):
    return await client.delete(f"/invitations/{invitation_id}", headers=headers)


async def test_the_list_shows_a_pending_invitation_with_its_address_global_role_sender_and_expiry(
    client, root, root_user, mailer
):
    invitation_id, token = await invited(client, root, mailer, "New@Example.com", role="admin")

    (invitation,) = await listed(client, root)

    assert invitation == {
        "id": invitation_id,
        "email": "new@example.com",
        "role": "admin",
        "status": "pending",
        "expired": False,
        # 72 hours after START.
        "expires_at": "2026-11-20T09:30:00Z",
        "created_at": invitation["created_at"],
        "invited_by": {"id": str(root_user.id), "email": "root@example.com", "full_name": "Root Admin"},
    }
    assert token not in str(invitation)


async def test_the_list_tells_an_expired_invitation_from_a_pending_one(client, root, mailer, clock):
    await invited(client, root, mailer, "old@example.com")
    clock.pass_(hours=1)
    await invited(client, root, mailer, "fresh@example.com")
    clock.pass_(hours=71)

    invitations = await listed(client, root)

    # Newest first. The older one expired this very moment.
    assert [(i["email"], i["status"], i["expired"]) for i in invitations] == [
        ("fresh@example.com", "pending", False),
        ("old@example.com", "pending", True),
    ]


async def test_accepted_and_revoked_invitations_are_absent_from_the_list(client, root, mailer):
    _, accepted_token = await invited(client, root, mailer, "accepted@example.com")
    assert (await accept(client, accepted_token)).status_code == 200
    revoked_id, _ = await invited(client, root, mailer, "revoked@example.com")
    assert (await revoke(client, root, revoked_id)).status_code == 204
    await invited(client, root, mailer, "waiting@example.com")

    assert [i["email"] for i in await listed(client, root)] == ["waiting@example.com"]


async def _hub_administrator(sessions) -> User:
    user = await add_user(sessions, "hubadmin@example.com", name="Hub Admin")
    async with sessions() as session:
        hub = Hub(name="Hub")
        session.add(hub)
        await session.flush()
        session.add(HubMembership(hub_id=hub.id, user_id=user.id, role=HubRole.admin))
        await session.commit()
    return user


@pytest.mark.parametrize("who", ["user", "hub administrator", "nobody"])
async def test_only_system_administrators_can_list_resend_and_revoke(client, root, mailer, sessions, who):
    invitation_id, token = await invited(client, root, mailer, "new@example.com")
    if who == "user":
        headers = signed_in(await add_user(sessions, "plain@example.com", name="Plain"))
    elif who == "hub administrator":
        headers = signed_in(await _hub_administrator(sessions))
    else:
        headers = {}
    refused = 401 if who == "nobody" else 403

    assert (await client.get("/invitations", headers=headers)).status_code == refused
    assert (await resend(client, headers, invitation_id)).status_code == refused
    assert (await revoke(client, headers, invitation_id)).status_code == refused

    # Nothing happened: no second email, and the link still works.
    assert len(mailer.sent) == 1
    assert (await accept(client, token)).status_code == 200


async def test_after_a_resend_the_earlier_link_is_refused_and_the_new_one_works(client, root, mailer):
    invitation_id, earlier = await invited(client, root, mailer, "new@example.com", role="admin")

    response = await resend(client, root, invitation_id)

    assert response.status_code == 200, response.text
    assert len(mailer.sent) == 2
    assert mailer.sent[1].to == "new@example.com"
    new = token_in(mailer.sent[1])
    assert new != earlier
    assert new not in response.text
    refused = await accept(client, earlier)
    assert (refused.status_code, refused.json()) == (410, NOT_VALID)
    accepted = await accept(client, new)
    assert accepted.status_code == 200, accepted.text
    session = {"Authorization": f"Bearer {accepted.json()['access_token']}"}
    assert (await client.get("/auth/me", headers=session)).json()["role"] == "admin"


async def test_a_resend_starts_the_72_hours_anew(client, root, mailer, clock):
    invitation_id, _ = await invited(client, root, mailer, "new@example.com")
    clock.pass_(hours=50)

    response = await resend(client, root, invitation_id)

    # 72 hours after the resend, which is 50 hours after START.
    assert response.json()["expires_at"] == "2026-11-22T11:30:00Z"
    assert "22 November 2026, 11:30 UTC" in mailer.sent[1].text
    (invitation,) = await listed(client, root)
    assert (invitation["id"], invitation["expires_at"]) == (invitation_id, "2026-11-22T11:30:00Z")
    # The first sending would have run out 22 hours from now; the resent link outlives it.
    clock.pass_(hours=71, minutes=59)
    assert (await accept(client, token_in(mailer.sent[1]))).status_code == 200


async def test_a_resend_works_on_an_expired_invitation(client, root, mailer, clock):
    invitation_id, earlier = await invited(client, root, mailer, "new@example.com")
    clock.pass_(hours=100)
    assert (await listed(client, root))[0]["expired"] is True

    response = await resend(client, root, invitation_id)

    assert response.status_code == 200, response.text
    assert (await listed(client, root))[0]["expired"] is False
    assert (await accept(client, earlier)).status_code == 410
    assert (await accept(client, token_in(mailer.sent[1]))).status_code == 200


async def test_when_the_email_of_a_resend_cannot_be_sent_the_earlier_link_stays_as_it_was(
    client, root, mailer, clock
):
    invitation_id, earlier = await invited(client, root, mailer, "new@example.com")
    clock.pass_(hours=10)
    mailer.fail = True

    response = await resend(client, root, invitation_id)

    assert response.status_code == 502
    assert response.json() == {
        "detail": "The invitation email could not be sent, so the invitation is as it was before"
    }
    # Neither the expiry nor the link changed.
    assert (await listed(client, root))[0]["expires_at"] == "2026-11-20T09:30:00Z"
    assert (await accept(client, earlier)).status_code == 200


async def test_a_revoked_invitations_link_is_refused_like_any_other_unusable_link(client, root, mailer):
    invitation_id, token = await invited(client, root, mailer, "new@example.com")

    response = await revoke(client, root, invitation_id)

    assert response.status_code == 204
    refused = await accept(client, token)
    unknown = await accept(client, "no-such-token")
    assert (refused.status_code, refused.json()) == (410, NOT_VALID)
    assert refused.content == unknown.content
    assert (await client.get("/users", headers=root)).json()[0]["email"] == "root@example.com"
    assert len((await client.get("/users", headers=root)).json()) == 1


async def test_after_a_revoke_the_address_can_be_invited_again(client, root, mailer):
    invitation_id, revoked_token = await invited(client, root, mailer, "new@example.com")
    assert (await client.post("/invitations", headers=root, json={"email": "new@example.com"})).json() == {
        "detail": ALREADY_INVITED
    }
    await revoke(client, root, invitation_id)

    again_id, token = await invited(client, root, mailer, "new@example.com")

    assert again_id != invitation_id
    assert [i["id"] for i in await listed(client, root)] == [again_id]
    assert (await accept(client, revoked_token)).status_code == 410
    assert (await accept(client, token)).status_code == 200


async def test_an_expired_invitation_can_be_revoked(client, root, mailer, clock):
    invitation_id, _ = await invited(client, root, mailer, "new@example.com")
    clock.pass_(hours=100)

    assert (await revoke(client, root, invitation_id)).status_code == 204

    assert await listed(client, root) == []


@pytest.mark.parametrize("became", ["accepted", "revoked"])
async def test_an_invitation_that_left_the_list_can_be_neither_resent_nor_revoked(client, root, mailer, became):
    invitation_id, token = await invited(client, root, mailer, "new@example.com")
    if became == "accepted":
        await accept(client, token)
    else:
        await revoke(client, root, invitation_id)

    answers = [await resend(client, root, invitation_id), await revoke(client, root, invitation_id)]

    assert [answer.status_code for answer in answers] == [404, 404]
    assert answers[0].json() == {"detail": "This invitation does not exist or is no longer pending"}
    assert len(mailer.sent) == 1


async def test_an_unknown_invitation_can_be_neither_resent_nor_revoked(client, root):
    unknown = "00000000-0000-0000-0000-000000000000"

    assert (await resend(client, root, unknown)).status_code == 404
    assert (await revoke(client, root, unknown)).status_code == 404


@pytest.mark.parametrize("fate", ["deactivated", "demoted"])
@pytest.mark.parametrize("action", ["accept", "resend", "revoke"])
async def test_an_invitation_outlives_its_senders_deactivation_or_demotion(
    client, root, mailer, sessions, fate, action
):
    sender = await add_user(sessions, "sender@example.com", name="Former Sender", role=GlobalRole.admin)
    invitation_id, token = await invited(client, signed_in(sender), mailer, "new@example.com")
    change = {"is_active": False} if fate == "deactivated" else {"role": "user"}
    assert (await client.patch(f"/users/{sender.id}", headers=root, json=change)).status_code == 200

    # Still listed, still naming who sent it.
    (invitation,) = await listed(client, root)
    assert invitation["invited_by"]["full_name"] == "Former Sender"
    assert invitation["expired"] is False

    if action == "accept":
        assert (await accept(client, token)).status_code == 200
    elif action == "resend":
        assert (await resend(client, root, invitation_id)).status_code == 200
        assert (await accept(client, token_in(mailer.sent[-1]))).status_code == 200
    else:
        assert (await revoke(client, root, invitation_id)).status_code == 204
        assert await listed(client, root) == []


async def test_the_email_of_a_resend_names_the_system_administrator_who_sent_it_again(
    client, root, mailer, sessions
):
    sender = await add_user(sessions, "sender@example.com", name="First Sender", role=GlobalRole.admin)
    invitation_id, _ = await invited(client, signed_in(sender), mailer, "new@example.com")

    await resend(client, root, invitation_id)

    assert "First Sender" in mailer.sent[0].text
    assert "Root Admin has invited you" in mailer.sent[1].text
    # The list names whoever sent the invitation last.
    assert (await listed(client, root))[0]["invited_by"]["full_name"] == "Root Admin"


async def test_inviting_an_address_with_a_pending_or_expired_invitation_points_to_send_again(
    client, root, mailer, clock
):
    await invited(client, root, mailer, "pending@example.com")
    clock.pass_(hours=100)
    await invited(client, root, mailer, "Fresh@example.com")

    answers = [
        await client.post("/invitations", headers=root, json={"email": address})
        for address in ("pending@example.com", "fresh@EXAMPLE.com")
    ]

    assert [answer.status_code for answer in answers] == [409, 409]
    assert [answer.json() for answer in answers] == [{"detail": ALREADY_INVITED}, {"detail": ALREADY_INVITED}]
    assert len(mailer.sent) == 2

