"""Email links: the single-use links a user is emailed to reset their password or to end a lockout.

The link reaches the person only by email and the database keeps only a hash of
its token (ADR-0006). A user has one link of a kind at a time, in a table of its
own keyed by the user: a new email replaces it, using it removes it. An
invitation link is one too, but it is kept by its invitation, not by a user, and
is sent while the system administrator waits, so it has its own code.
"""

import logging
from datetime import datetime, timedelta
from typing import TypeVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import PasswordReset, UnlockLink, User
from course_work.security import hash_link_token, new_link_token
from course_work.security_events import EventType
from course_work.services.mail import Email, Mailer, MailError
from course_work.services.wiki_wide_settings import WikiWideSetting

logger = logging.getLogger(__name__)

# A user is emailed at most one link of a kind in this time, one minute until a system administrator sets another.
# Without it, whoever knows an address could void each link before its owner opens it, and fill their inbox.
LINK_INTERVAL_MINUTES = 1
LINK_INTERVAL_MINUTES_AT_LEAST = 1
LINK_INTERVAL_MINUTES_AT_MOST = 60

LINK_INTERVAL = WikiWideSetting(
    "link_interval", {"minutes": LINK_INTERVAL_MINUTES}, EventType.link_interval_set, prefix="link_interval_"
)

Link = TypeVar("Link", PasswordReset, UnlockLink)


class LinkNotValid(Exception):
    """The link cannot be used. One refusal for every reason, so the answer does not say which. `user_id` is the user
    it was emailed to, when it names one, for its security event."""

    message = "This link is no longer valid."

    def __init__(self, user_id: UUID | None = None) -> None:
        super().__init__(self.message)
        self.user_id = user_id


async def active_user_to_email(session: AsyncSession, email: str) -> User | None:
    """The active user with this address, if any.

    Their row is held until the transaction ends, so that requests arriving at once send one email.
    """
    user = await session.scalar(select(User).where(User.email == email.lower()).with_for_update())
    return user if user is not None and user.is_active else None


async def sent_recently(session: AsyncSession, link: PasswordReset | UnlockLink | None, now: datetime) -> bool:
    """Whether the link was emailed inside the link interval in force, too short a while ago for another to be sent;
    it then stays the one that works."""
    if link is None:
        return False
    return link.sent_at > now - timedelta(minutes=(await LINK_INTERVAL.get(session))["minutes"])


async def store_link(session: AsyncSession, kind: type[Link], user_id: UUID, **fields) -> str:
    """Make a new link of this kind the user's only one, and return the token for the email; only its hash is kept."""
    token = new_link_token()
    row = {"token_hash": hash_link_token(token), **fields}
    await session.execute(
        insert(kind).values(user_id=user_id, **row).on_conflict_do_update(index_elements=[kind.user_id], set_=row)
    )
    return token


async def send_or_log(mailer: Mailer, message: Email, what: str) -> None:
    """Send the email after the request was answered. The answer never says whether an email went out, so a failure
    is only logged; the person can ask again."""
    try:
        await mailer.send(message)
    except MailError:
        logger.exception("%s could not be sent", what)


async def redeem(
    session: AsyncSession, kind: type[Link], token: str, now: datetime, not_valid: type[LinkNotValid]
) -> tuple[Link, User]:
    """The link with this token and the user it was emailed to.

    The user's row is held first, then the link's, in the order a new link is
    emailed in: a link used while another is being emailed waits for it rather
    than deadlocking with it. The same link used twice at once is then used
    once. Raises `not_valid` unless the link exists, has not expired and its user is active.
    """
    token_hash = hash_link_token(token)
    user_id = await session.scalar(select(kind.user_id).where(kind.token_hash == token_hash))
    if user_id is None:
        raise not_valid()
    user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
    # Emailing a new link or using this one may have replaced or removed it while we waited for its user.
    link = await session.scalar(select(kind).where(kind.token_hash == token_hash).with_for_update())
    if link is None or link.expires_at <= now or user is None or not user.is_active:
        raise not_valid(user_id)
    return link, user
