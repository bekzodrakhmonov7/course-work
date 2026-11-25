"""What the wiki holds about one person, and its pseudonymisation (NFR-11).

Pseudonymising an account replaces its name and email by a pseudonym made from its id, which never changes, wherever
the wiki keeps them: the account, the invitations sent to the address and the count of failed sign-ins for it. The
account is deactivated and signed out. What it wrote and asked stays and points at the account, so it names the
pseudonym.

What it cannot reach: a security event of someone without an account keeps the address as given (append-only,
docs/adr/0018), so a sign-in tried with the address before the account existed, or after it was pseudonymised, keeps
it; and the text people wrote in pages or questions is not searched for a name.
"""

from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import FailedSignIns, Invitation, User
from course_work.services.sessions import end_sessions_of
from course_work.services.two_step_sign_in import forget_remembered_browsers


def pseudonym_of(user_id: UUID) -> tuple[str, str]:
    """The name and the email an account is pseudonymised to: the same for it every time, another's for every other."""
    return f"Former user {user_id.hex[:8]}", f"former-user-{user_id.hex}@pseudonymised.example"


async def pseudonymise(session: AsyncSession, user: User) -> None:
    """Replace `user`'s name and email by their pseudonym, and deactivate and sign them out. The caller commits."""
    name, email = pseudonym_of(user.id)
    await session.execute(update(Invitation).where(Invitation.email == user.email).values(email=email))
    await session.execute(delete(FailedSignIns).where(FailedSignIns.email == user.email))
    user.full_name, user.email = name, email
    if user.is_active:
        user.is_active = False
        await forget_remembered_browsers(session, user)
        await end_sessions_of(session, user)
