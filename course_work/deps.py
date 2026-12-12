from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import BackgroundTasks, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.config import get_settings
from course_work.data_keys import DataKeys
from course_work.database import act_for, get_session
from course_work.hub_access import HubAccess, HubAccessRefused
from course_work.hub_acts import HubAct
from course_work.refused_access import AccessRefusal, Refused, remember_actor
from course_work.models import GlobalRole, Hub, User
from course_work.security_events import EventType, ObjectType, Outcome
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.attachments import AttachmentLimits, Attachments, Storage
from course_work.services.invitations import Invitations
from course_work.services.lockouts import Lockouts
from course_work.services.mail import Mailer, SmtpMailer
from course_work.services.mail_settings import MailServer, mail_server
from course_work.services.pages import Pages
from course_work.services.password_resets import PasswordResets
from course_work.services.search_index import SearchIndex
from course_work.services.sessions import COOKIE_NAME, Sessions
from course_work.services.storage import get_storage_service
from course_work.services.two_step_sign_in import SetUpDue, TwoStepSignIn
from course_work.settings_for_tests import SettingsForTests

async def get_db() -> AsyncIterator[AsyncSession]:
    async for session in get_session():
        yield session


def get_search_index(request: Request) -> SearchIndex:
    """The application's search index (built in `create_app`); tests override this."""
    return request.app.state.search_index


def get_settings_for_tests(request: Request) -> SettingsForTests:
    """The settings for tests only the application started with (built in `create_app`); tests override this."""
    return request.app.state.settings_for_tests


async def get_model_giver(request: Request) -> ModelGiver:
    """The module that gives a model (built in `create_app`), the registry read afresh for this request; tests override
    this."""
    model_giver = request.app.state.model_giver
    await model_giver.refresh()
    return model_giver


def get_storage() -> Storage:
    """The attachment storage; tests override this."""
    return get_storage_service()


def get_data_keys(request: Request) -> DataKeys:
    """The data keys the application started with (read in `create_app`)."""
    return request.app.state.data_keys


async def get_mail_server(
    session: AsyncSession = Depends(get_db), data_keys: DataKeys = Depends(get_data_keys)
) -> MailServer:
    """The mail server in force, read for this request."""
    return await mail_server(session, data_keys)


def get_mailer(server: MailServer = Depends(get_mail_server)) -> Mailer:
    """What sends the wiki's email, through the mail server in force; tests override this with a recorder."""
    return SmtpMailer(server)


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
    data_keys: DataKeys = Depends(get_data_keys),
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
        data_keys=data_keys,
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
    storage: Storage = Depends(get_storage),
    now: Callable[[], datetime] = Depends(get_now),
) -> Attachments:
    """The attachments, for this request: its session, its background tasks for follow-up work, and the clock."""
    return Attachments(
        session,
        storage=storage,
        defer=background_tasks.add_task,
        limits=attachment_limits(),
        now=now,
    )


def get_pages(
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    now: Callable[[], datetime] = Depends(get_now),
) -> Pages:
    """The pages, for this request: its session, its attachments and the clock."""
    return Pages(session, attachments=attachments, now=now)


def get_sessions(
    session: AsyncSession = Depends(get_db), now: Callable[[], datetime] = Depends(get_now)
) -> Sessions:
    """The sessions, for this request: its database session and the clock they expire by."""
    return Sessions(session, now=now)


@dataclass(frozen=True)
class SignedIn:
    """Whose session the request carries, and whether it is a set-up session."""

    user: User
    for_set_up_only: bool


async def get_signed_in(
    request: Request, session: AsyncSession = Depends(get_db), sessions: Sessions = Depends(get_sessions)
) -> SignedIn:
    """The session the request's cookie carries, a set-up session included; using it keeps it from going idle.

    Only setting up an authenticator, "who am I" and signing out take a set-up session.
    """
    not_signed_in = Refused(AccessRefusal.not_signed_in, status.HTTP_401_UNAUTHORIZED, "Could not validate credentials")
    token = request.cookies.get(COOKIE_NAME)
    signed_in = await sessions.resume(token) if token else None
    if signed_in is None:
        raise not_signed_in
    user = await session.get(User, signed_in.user_id)
    if user is None or not user.is_active:
        raise not_signed_in
    remember_actor(request, user.id)
    return SignedIn(user=user, for_set_up_only=signed_in.for_set_up_only)


async def get_current_user(
    signed_in: SignedIn = Depends(get_signed_in), session: AsyncSession = Depends(get_db)
) -> User:
    """The signed-in user. A set-up session is refused: it opens nothing until an authenticator is set up.

    From here on the request's database session acts for the user: the database's rules open the hubs they are a
    member of, and nothing else (SR-04, `course_work.database.act_for`)."""
    if signed_in.for_set_up_only:
        raise SetUpDue()
    await act_for(session, signed_in.user.id)
    return signed_in.user


def get_hub_access(
    request: Request,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
    model_giver: ModelGiver = Depends(get_model_giver),
) -> HubAccess:
    """Who may do what in a hub, for the signed-in user of this request (docs/adr/0015). Each refusal is a security
    event, kept in a session of its own although the request's transaction rolls back."""

    async def record_refusal(act: HubAct, hub_id: UUID, refused: HubAccessRefused) -> None:
        await security_events.record_alone(
            request.app.state.sessions,
            EventType.hub_access_refused,
            actor_id=current_user.id,
            target=(ObjectType.hub, hub_id),
            hub=hub_id,
            outcome=Outcome.refused,
            details={"act": act, "refusal": type(refused).__name__},
        )

    return HubAccess(session, pages, current_user, model_giver, on_refused=record_refusal)


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Require a system administrator: any global role other than `user`."""
    if current_user.role == GlobalRole.user:
        raise Refused(AccessRefusal.not_administrator, status.HTTP_403_FORBIDDEN, "Administrator access required")
    return current_user


async def get_hub_or_404(session: AsyncSession, hub_id: UUID) -> Hub:
    """The hub, for the routes of a system administrator; members are asked of the module of hub access."""
    hub = await session.get(Hub, hub_id)
    if hub is None:
        raise Refused(AccessRefusal.not_found, status.HTTP_404_NOT_FOUND, "Hub not found")
    return hub
