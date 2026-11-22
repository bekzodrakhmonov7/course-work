"""The wiki's API for tests that go through HTTP: a client, and users to sign in with.

`wiki_client` builds the application over the test database with fakes at its
seams. The `add_*` helpers store users directly, the way the `wiki` fixture
does, so a test does not depend on how a person comes to have a user in the
wiki. Every user they store has the password `PASSWORD` and signs in with `login`,
and has acknowledged the AI notice unless told otherwise (`acknowledged=False`).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache
from itertools import count
from uuid import UUID

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from course_work.bootstrap import bootstrap_starter_hub
from course_work.deps import (
    attachment_limits,
    get_db,
    get_mailer,
    get_model_giver,
    get_now,
    get_search_index,
    get_storage,
)
from course_work.main import create_app
from course_work.models import AiNoticeAcknowledgment, GlobalRole, User
from course_work.schemas import UserPublic
from course_work.security import create_access_token, hash_password
from course_work.services import ai_notice
from course_work.services.attachments import Attachments
from course_work.services.indexing import IndexingWorker
from course_work.services.mail import Email
from course_work.services.pages import Pages
from course_work.services.question_records import KEPT_DAYS
from course_work.services.search_index import SearchIndex
from tests.fakes import Clock, Deferred, FakeProviders, FakeStorageService, RecordingMailer, make_search_index

PASSWORD = "long-secure-password"
WRONG_PASSWORD = "not-the-password-at-all"

# What sign-in answers while the address is locked out, whatever the password.
LOCKED_OUT = {
    "detail": (
        "Too many sign-in attempts. Please try again in 15 minutes, "
        "or get an email with a link to sign in sooner."
    ),
    "code": "lockout",
}


class WikiClient(AsyncClient):
    """An HTTP client for the wiki that also knows what the wiki behind it is built on."""

    app: FastAPI
    sessions: async_sessionmaker
    search_index: SearchIndex
    # The fake registry every model of the wiki comes from, with what each model was given.
    providers: FakeProviders
    worker: IndexingWorker
    storage: FakeStorageService
    mailer: RecordingMailer
    clock: Clock


@asynccontextmanager
async def wiki_client(
    sessions: async_sessionmaker,
    *,
    storage: FakeStorageService | None = None,
    extractor=None,
    embedding=None,
    scan_verdicts=None,
) -> AsyncIterator[WikiClient]:
    """The application over the test database, with no users yet.

    The search index is a real one with fakes for Docling and storage, and every model comes from the fake registry
    `client.providers`: the on-premises provider's embedding model and what its answering model answers the content scan
    with are `embedding` and `scan_verdicts` when given, as `make_search_index` takes them. A saved page is searchable once the worker has run:
    `run_the_worker`.
    """

    async def override_get_db():
        async with sessions() as session:
            yield session

    storage = storage or FakeStorageService()
    providers = FakeProviders(sessions, embedding=embedding, scan_verdicts=scan_verdicts)
    search_index = make_search_index(sessions, storage=storage, extractor=extractor, providers=providers)
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    # What the app opens a session of its own from, a refused act's security event among them.
    app.state.sessions = sessions
    app.dependency_overrides[get_search_index] = lambda: search_index
    app.dependency_overrides[get_model_giver] = lambda: providers.model_giver
    app.dependency_overrides[get_storage] = lambda: storage
    # Email is recorded, never sent: read it from `client.mailer.sent`.
    mailer = RecordingMailer()
    app.dependency_overrides[get_mailer] = lambda: mailer
    # Invitation and reset links expire by a clock the test moves: `client.clock.pass_(hours=...)`.
    clock = Clock()
    app.dependency_overrides[get_now] = lambda: clock
    # The limiter is shared by every application in the process: without this, limits accumulate across tests.
    app.state.limiter.reset()
    async with WikiClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        client.app = app
        client.sessions = sessions
        client.search_index = search_index
        client.providers = providers
        # The wiki's second process, over the same database and clock; the test steps it.
        client.worker = IndexingWorker(session_factory=sessions, search_index=search_index, now=clock)
        client.storage = storage
        client.mailer = mailer
        client.clock = clock
        yield client


@cache
def _password_hash() -> str:
    """One real hash of `PASSWORD` for every user: hashing costs tens of milliseconds."""
    return hash_password(PASSWORD)


def _new_user(email: str, role: GlobalRole, *, full_name: str | None = None, is_active: bool = True) -> User:
    return User(
        email=email,
        password_hash=_password_hash(),
        full_name=full_name or email.split("@")[0],
        role=role,
        is_active=is_active,
    )


def _acknowledging(client: WikiClient, user: User) -> AiNoticeAcknowledgment:
    """The acknowledgment of the AI notice as a user stored here has it: of the current version and the period
    before any is set, at the test's clock."""
    return AiNoticeAcknowledgment(
        user_id=user.id, acknowledged_at=client.clock(), version=ai_notice.VERSION, kept_days=KEPT_DAYS
    )


async def _add(client: WikiClient, email: str, role: GlobalRole, *, acknowledged: bool = True, **details) -> dict:
    async with client.sessions() as session:
        user = _new_user(email, role, **details)
        session.add(user)
        await session.flush()
        if acknowledged:
            session.add(_acknowledging(client, user))
        await session.commit()
        await session.refresh(user)
        return _as_the_api_shows(user)


def _as_the_api_shows(user: User) -> dict:
    return UserPublic.model_validate(user).model_dump(mode="json")


async def add_first_system_administrator(client: WikiClient, email: str, *, acknowledged: bool = True) -> dict:
    """Store the wiki's first user: a system administrator, with the starter hub and its page.

    The starter page is in the search index when this returns.
    """
    deferred = Deferred()
    async with client.sessions() as session:
        attachments = Attachments(
            session,
            storage=client.storage,
            defer=deferred,
            limits=attachment_limits(),
            now=client.clock,
        )
        pages = Pages(session, attachments=attachments, now=client.clock)
        user = _new_user(email, GlobalRole.admin)
        session.add(user)
        await session.flush()
        if acknowledged:
            session.add(_acknowledging(client, user))
        starter_page = await bootstrap_starter_hub(session, user, pages)
        assert starter_page is not None, "the wiki already has its starter hub"
        await session.refresh(user)
        shown = _as_the_api_shows(user)
    await deferred.run()
    await run_the_worker(client)
    return shown


async def run_the_worker(client: WikiClient) -> None:
    """Step the worker until no work is due: every page saved by now is searchable, unless its indexing failed."""
    while await client.worker.step() is not None:
        pass


async def add_system_administrator(
    client: WikiClient, email: str, *, full_name: str | None = None, acknowledged: bool = True
) -> dict:
    """Store a further system administrator. Their name is the address's local part unless given."""
    return await _add(client, email, GlobalRole.admin, full_name=full_name, acknowledged=acknowledged)


async def add_user(
    client: WikiClient,
    email: str,
    *,
    full_name: str | None = None,
    is_active: bool = True,
    acknowledged: bool = True,
) -> dict:
    """Store an ordinary user: global role `user`, a member of no hub.

    Their name is the address's local part unless given.
    """
    return await _add(
        client, email, GlobalRole.user, full_name=full_name, is_active=is_active, acknowledged=acknowledged
    )


async def security_events(client: WikiClient, **query) -> list[dict]:
    """The first page of the security events, newest first, as a system administrator reads them: one stored for
    reading them, at the first call, if the test has none of its own to read with."""
    reader = getattr(client, "events_reader", None)
    if reader is None:
        reader = client.events_reader = await _add(client, "events-reader@example.com", GlobalRole.admin)
    read = await client.get("/admin/security-events", headers=signed_in(reader), params=query)
    assert read.status_code == 200, read.text
    return read.json()["events"]


def signed_in(user: dict) -> dict[str, str]:
    """The header of a session of `user`, without signing in over HTTP: sign-in is limited to 5 a minute."""
    return auth_header(create_access_token(UUID(user["id"])))


def token_in(email: Email) -> str:
    """The token of the link an invitation or reset email carries."""
    return email.text.split("token=")[1].split()[0]


async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> str:
    """Sign in over HTTP and return the token. Sign-in is limited to 5 a minute, so to 5 a test."""
    response = await client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


_client_addresses = count(1)


def from_elsewhere(client: WikiClient) -> AsyncClient:
    """A client of the same wiki at a client address nobody used before: one address may ask a route 5 times a minute."""
    high, low = divmod(next(_client_addresses), 256)
    transport = ASGITransport(app=client.app, client=(f"10.{high}.{low}.1", 50000))
    return AsyncClient(transport=transport, base_url="http://test")


async def sign_in_from_elsewhere(client: WikiClient, email: str, password: str = WRONG_PASSWORD):
    """Sign in from a client address nobody signed in from before; the answer, whatever it is."""
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/token", data={"username": email, "password": password})


async def fail_to_sign_in(client: WikiClient, email: str, times: int) -> list[int]:
    """Sign in with a wrong password `times` times, from elsewhere each time; the statuses of the answers."""
    return [(await sign_in_from_elsewhere(client, email)).status_code for _ in range(times)]


async def ask_for_unlock_link(client: WikiClient, email: str):
    """Ask for an unlock link from a client address nobody asked from before."""
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/unlock-link", json={"email": email})
