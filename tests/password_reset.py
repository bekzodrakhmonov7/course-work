from httpx import AsyncClient

from tests.api import token_in
from tests.fakes import RecordingMailer

NEW_PASSWORD = "a-newly-chosen-password"


async def request_reset(client: AsyncClient, email: str):
    return await client.post("/auth/password-reset", json={"email": email})


async def ask_for_reset_link(client: AsyncClient, mailer: RecordingMailer, email: str) -> str:
    """Ask for a reset link for `email` and return the token of the link the email carries."""
    before = len(mailer.sent)
    assert (await request_reset(client, email)).status_code == 204
    assert len(mailer.sent) == before + 1
    return token_in(mailer.sent[-1])


async def reset_password(client: AsyncClient, token: str, password: str = NEW_PASSWORD):
    return await client.post("/auth/password-reset/confirm", json={"token": token, "password": password})
