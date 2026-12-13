from uuid import UUID

from sqlalchemy import select

from course_work.models import SignInSession
from tests.api import WikiClient


async def sessions_of(client: WikiClient, user: dict) -> list[SignInSession]:
    async with client.sessions() as session:
        return list(
            await session.scalars(select(SignInSession).where(SignInSession.user_id == UUID(user["id"])))
        )
