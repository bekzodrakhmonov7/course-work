from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import jwt
from fastapi import BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.config import get_settings
from course_work.database import get_session
from course_work.hub_access import HubAccess
from course_work.models import GlobalRole, Hub, HubMembership, HubRole, User
from course_work.security import authenticator_secret_key, decode_access_token
from course_work.services.attachments import AttachmentLimits, Attachments, Storage
from course_work.services.invitations import Invitations
from course_work.services.lockouts import Lockouts
from course_work.services.mail import Mailer, SmtpMailer
from course_work.services.pages import Pages
from course_work.services.password_resets import PasswordResets
from course_work.services.search_index import SearchIndex
from course_work.services.storage import get_storage_service
from course_work.services.two_step_sign_in import SetUpDue, TwoStepSignIn

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

HUB_READ_ROLES = {HubRole.admin, HubRole.editor, HubRole.viewer}
HUB_WRITE_ROLES = {HubRole.admin, HubRole.editor}


async def get_db() -> AsyncIterator[AsyncSession]:
    async for session in get_session():
        yield session


def get_search_index(request: Request) -> SearchIndex:
    """The application's search index (built in `create_app`); tests override this."""
    return request.app.state.search_index


def get_storage() -> Storage:
    """The attachment storage; tests override this."""
    return get_storage_service()


def get_mailer() -> Mailer:
    """What sends the wiki's email; tests override this with a recorder."""
    return SmtpMailer(get_settings())


def get_now() -> Callable[[], datetime]:
    """The clock that links expire and lockouts end by; tests override this."""
    return lambda: datetime.now(UTC)


def get_invitations(
    session: AsyncSession = Depends(get_db),
    mailer: Mailer = Depends(get_mailer),
    now: Callable[[], datetime] = Depends(get_now),
) -> Invitations:
    """The invitations, for this request."""
    settings = get_settings()
    return Invitations(
        session, mailer=mailer, public_url=settings.public_url, wiki_name=settings.app_name, now=now
    )


def get_lockouts(
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db),
    mailer: Mailer = Depends(get_mailer),
    now: Callable[[], datetime] = Depends(get_now),
) -> Lockouts:
    """The lockouts, for this request: its session, and its background tasks for sending the email."""
    settings = get_settings()
    return Lockouts(
        session,
        mailer=mailer,
        public_url=settings.public_url,
        wiki_name=settings.app_name,
        now=now,
        defer=background_tasks.add_task,
    )


def get_two_step_sign_in(
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db),
    mailer: Mailer = Depends(get_mailer),
    now: Callable[[], datetime] = Depends(get_now),
) -> TwoStepSignIn:
    """Two-step sign-in, for this request: its session, and its background tasks for sending the email."""
    return TwoStepSignIn(
        session,
        mailer=mailer,
        wiki_name=get_settings().app_name,
        now=now,
        defer=background_tasks.add_task,
        secret_key=authenticator_secret_key(),
    )


def get_password_resets(
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db),
    mailer: Mailer = Depends(get_mailer),
    now: Callable[[], datetime] = Depends(get_now),
    lockouts: Lockouts = Depends(get_lockouts),
) -> PasswordResets:
    """The password resets, for this request: its session, and its background tasks for sending the email."""
    settings = get_settings()
    return PasswordResets(
        session,
        lockouts=lockouts,
        mailer=mailer,
        public_url=settings.public_url,
        wiki_name=settings.app_name,
        now=now,
        defer=background_tasks.add_task,
    )


def attachment_limits() -> AttachmentLimits:
    """The sizes no attachment may exceed, as the installation's configuration sets them."""
    return AttachmentLimits.from_settings(get_settings())


def get_attachments(
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db),
    search_index: SearchIndex = Depends(get_search_index),
    storage: Storage = Depends(get_storage),
) -> Attachments:
    """The attachments, for this request: its session, and its background tasks for follow-up work."""
    return Attachments(
        session,
        search_index=search_index,
        storage=storage,
        defer=background_tasks.add_task,
        limits=attachment_limits(),
    )


def get_pages(
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db),
    search_index: SearchIndex = Depends(get_search_index),
    attachments: Attachments = Depends(get_attachments),
    now: Callable[[], datetime] = Depends(get_now),
) -> Pages:
    """The pages, for this request: its session, its background tasks for follow-up work, and the clock."""
    return Pages(
        session, search_index=search_index, attachments=attachments, defer=background_tasks.add_task, now=now
    )


@dataclass(frozen=True)
class SignedIn:
    """Whose session the request carries, and whether it is a set-up session."""

    user: User
    for_set_up_only: bool


async def get_signed_in(token: str = Depends(oauth2_scheme), session: AsyncSession = Depends(get_db)) -> SignedIn:
    """The session of the request, a set-up session included. Only setting up an authenticator and "who am I" take one."""
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        user_id = UUID(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise credentials_error from None

    user = await session.get(User, user_id)
    if user is None:
        raise credentials_error

    if not user.is_active:
        raise credentials_error
    return SignedIn(user=user, for_set_up_only=payload.get("set_up") is True)


async def get_current_user(signed_in: SignedIn = Depends(get_signed_in)) -> User:
    """The signed-in user. A set-up session is refused: it opens nothing until an authenticator is set up."""
    if signed_in.for_set_up_only:
        raise SetUpDue()
    return signed_in.user


def get_hub_access(
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> HubAccess:
    """Who may do what in a hub, for the signed-in user of this request (docs/adr/0015)."""
    return HubAccess(session, pages, current_user)


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Require a system administrator: any global role other than `user`."""
    if current_user.role == GlobalRole.user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required")
    return current_user


async def get_hub_or_404(session: AsyncSession, hub_id: UUID) -> Hub:
    hub = await session.get(Hub, hub_id)
    if hub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hub not found")
    return hub


async def get_hub_membership(
    session: AsyncSession, hub_id: UUID, user_id: UUID
) -> HubMembership | None:
    return await session.scalar(
        select(HubMembership).where(
            HubMembership.hub_id == hub_id,
            HubMembership.user_id == user_id,
        )
    )


async def require_hub_access(session: AsyncSession, hub_id: UUID, user: User) -> HubMembership:
    """Require a member of the hub. The global role gives nothing here (docs/adr/0008)."""
    membership = await get_hub_membership(session, hub_id, user.id)
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hub access required")
    return membership


async def require_hub_role(
    session: AsyncSession,
    hub_id: UUID,
    user: User,
    allowed_roles: set[HubRole],
) -> HubMembership:
    membership = await require_hub_access(session, hub_id, user)
    if membership.role not in allowed_roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient hub role")
    return membership
