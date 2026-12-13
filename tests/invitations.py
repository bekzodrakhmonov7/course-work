from httpx import AsyncClient

from tests.api import PASSWORD, token_in
from tests.fakes import RecordingMailer


async def invited(client: AsyncClient, root: dict[str, str], mailer: RecordingMailer, email: str, **extra) -> str:
    """Invite `email` and return the token of the link the email carries."""
    response = await client.post("/invitations", headers=root, json={"email": email, **extra})
    assert response.status_code == 201, response.text
    return token_in(mailer.sent[-1])


async def accept_invitation(client: AsyncClient, token: str, *, full_name: str = "Nina Novak", password: str = PASSWORD):
    return await client.post(
        "/invitations/accept", json={"token": token, "full_name": full_name, "password": password}
    )


# What every refused link is answered with, whatever made it unusable.
NOT_VALID = {
    "detail": "This invitation is no longer valid. Ask a system administrator for a new one",
    "code": "invitation_not_valid",
}
