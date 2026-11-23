"""Sign-in does not apply the password rule: a password set before the rule keeps working."""

from httpx import AsyncClient

from course_work.models import User
from course_work.security import hash_password
from tests.api import auth_header, session_token_in



async def test_an_existing_user_whose_password_does_not_meet_the_rule_still_signs_in(client: AsyncClient, sessions):
    async with sessions() as session:
        session.add(User(email="old@example.com", password_hash=hash_password("old"), full_name="old"))
        await session.commit()

    response = await client.post("/auth/token", data={"username": "old@example.com", "password": "old"})

    assert response.status_code == 200, response.text
    me = await client.get("/auth/me", headers=auth_header(session_token_in(response)))
    assert me.json()["email"] == "old@example.com"
