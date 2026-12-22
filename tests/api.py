"""The wiki's API for tests that go through HTTP: a client, and users to sign in with.

`wiki_client` builds the application over the test database with fakes at its
seams. The `add_*` helpers store users directly, the way the `wiki` fixture
does, so a test does not depend on how a person comes to have a user in the
wiki. Every user they store has the password `PASSWORD` and signs in with `login`,
and has acknowledged the AI notice unless told otherwise (`acknowledged=False`).

A session is a cookie (docs/adr/0020). The clients here send the wiki's own
`Origin`, as its pages do, and keep no cookies between requests: a request
carries a session only when given one, `headers=await signed_in(client, user)`
or `headers=auth_header(await login(client, email))`.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from functools import cache
from itertools import count
from uuid import UUID

from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from course_work.bootstrap import bootstrap_starter_hub
from course_work.config import get_settings
from course_work.deps import (
    get_db,
    get_mail_server,
    get_mailer,
    get_model_asker,
    get_model_giver,
    get_now,
    get_search_index,
    get_storage,
)
from course_work.main import create_app
from course_work.models import AiNoticeAcknowledgment, GlobalRole, SignInSession, User
from course_work.schemas import UserPublic
from course_work.security import hash_password
from course_work.services import ai_notice
from course_work.services.ai.serving import ModelAsker
from course_work.services.attachments import Attachments
from course_work.services.indexing import IndexingWorker
from course_work.services.mail import Email
from course_work.services.malware_scan import ScannedStorage
from course_work.services.pages import Pages
from course_work.services.question_records import KEPT_DAYS
from course_work.services.search_index import SearchIndex
from course_work.services.sessions import COOKIE_NAME, Sessions
from course_work.settings_for_tests import NONE, SettingsForTests
from tests.accounts import sessions_as
from tests.fakes import Clock, Deferred, FakeProviderServices, FakeProviders, FakeStorageService, RecordingMailer, make_search_index

PASSWORD = "long-secure-password"

# What the wiki's own pages send as `Origin`: a request that changes data is refused without it.
OWN_ORIGIN = {"Origin": get_settings().public_url}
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
    # The providers' services as the wiki asks them which models they serve.
    provider_services: FakeProviderServices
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
    settings_for_tests: SettingsForTests = NONE,
    scanner=None,
) -> AsyncIterator[WikiClient]:
    """The application over the test database, with no users yet.

    The search index is a real one with fakes for Docling and storage, and every model comes from the fake registry
    `client.providers`: the on-premises provider's embedding model and what its answering model answers the content scan
    with are `embedding` and `scan_verdicts` when given, as `make_search_index` takes them. A saved page is searchable once the worker has run:
    `run_the_worker`. The API and the worker take `settings_for_tests`, none unless given; the test's own search index
    takes none. With a malware `scanner` (`tests.fakes.FakeScanner`), the API and the worker each store and read
    attachments behind the malware scan, as two processes of an installation do; `client.storage` stays the storage
    itself, behind no scan.
    """

    # The API connects as its database account, the worker as its own; the test arranges and inspects as the owner,
    # through `sessions` (tests/accounts.py).
    api_sessions, worker_sessions = sessions_as(sessions, "api"), sessions_as(sessions, "worker")

    async def override_get_db():
        async with api_sessions() as session:
            yield session

    storage = storage or FakeStorageService()
    providers = FakeProviders(api_sessions, embedding=embedding, scan_verdicts=scan_verdicts)
    # One search index per account, over the same fakes: the API's searches, the worker's indexes, and the test's
    # (`client.search_index`) looks as the owner, whom no rule binds.
    search_index = make_search_index(sessions, storage=storage, extractor=extractor, providers=providers)
    for_tests = {"providers": providers, "settings_for_tests": settings_for_tests}
    api_storage = worker_storage = storage
    if scanner is not None:
        api_storage, worker_storage = ScannedStorage(storage, scanner), ScannedStorage(storage, scanner)
    api_search_index = make_search_index(api_sessions, storage=api_storage, extractor=extractor, **for_tests)
    worker_search_index = make_search_index(worker_sessions, storage=worker_storage, extractor=extractor, **for_tests)
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    # What the app opens a session of its own from, a refused act's security event among them.
    app.state.sessions = api_sessions
    app.state.settings_for_tests = settings_for_tests
    app.dependency_overrides[get_search_index] = lambda: api_search_index
    async def model_giver():
        await providers.model_giver.refresh()
        return providers.model_giver

    app.dependency_overrides[get_model_giver] = model_giver
    app.state.model_giver = providers.model_giver
    app.dependency_overrides[get_storage] = lambda: api_storage
    # A provider asked whether it serves a model is a fake: `client.provider_services`.
    provider_services = FakeProviderServices()
    app.dependency_overrides[get_model_asker] = lambda: ModelAsker(transport=provider_services.transport)
    # Email is recorded, never sent: read it from `client.mailer.sent`.
    mailer = RecordingMailer()
    app.dependency_overrides[get_mailer] = lambda server=Depends(get_mail_server): mailer.through(server)
    # Invitation and reset links expire by a clock the test moves: `client.clock.pass_(hours=...)`.
    clock = Clock()
    app.dependency_overrides[get_now] = lambda: clock
    # The limiter is shared by every application in the process: without this, limits accumulate across tests.
    app.state.limiter.reset()
    async with WikiClient(transport=ASGITransport(app=app), base_url="http://test", headers=OWN_ORIGIN) as client:
        client.app = app
        client.sessions = sessions
        client.search_index = search_index
        client.providers = providers
        client.provider_services = provider_services
        # The wiki's second process, over the same database and clock; the test steps it.
        client.worker = IndexingWorker(session_factory=worker_sessions, search_index=worker_search_index, now=clock)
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
    reading them, at the first call, if the test has none of its own to read with. Its own earlier readings, each an
    event, are left out."""
    reader = getattr(client, "events_reader", None)
    if reader is None:
        reader = client.events_reader = await _add(client, "events-reader@example.com", GlobalRole.admin)
    read = await client.get("/admin/security-events", headers=await signed_in(client, reader), params=query)
    assert read.status_code == 200, read.text
    return [
        event
        for event in read.json()["events"]
        if not (event["type"] == "security_events_viewed" and event["actor"]["id"] == reader["id"])
    ]


async def signed_in(client: WikiClient, user: dict, *, for_set_up_only: bool = False) -> dict[str, str]:
    """The header of a new session of `user`, opened now by the wiki's clock, without signing in over HTTP: sign-in
    is limited to 5 a minute."""
    async with client.sessions() as session:
        stored = await session.get(User, UUID(user["id"]))
        token = await Sessions(session, now=client.clock).start(stored, for_set_up_only=for_set_up_only)
        await session.commit()
    return auth_header(token)


async def time_passes(client: WikiClient, *, to: datetime | None = None, **elapsed) -> None:
    """Move the wiki's clock on by `elapsed`, or to `to`, everyone signed in now having signed in anew by then: each
    session open now is as if opened at the new time, its header still carrying it.

    A session ends 30 minutes after its last request and 12 hours after it was opened (docs/adr/0020). A test that is
    not about sessions and lets more time pass between one person's requests moves the clock with this.
    """
    if to is None:
        client.clock.pass_(**elapsed)
    else:
        client.clock.now = to
    async with client.sessions() as session:
        await session.execute(update(SignInSession).values(started_at=client.clock(), last_used_at=client.clock()))
        await session.commit()


def token_in(email: Email) -> str:
    """The token of the link an invitation or reset email carries."""
    return email.text.split("token=")[1].split()[0]


async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> str:
    """Sign in over HTTP and return the session's token. Sign-in is limited to 5 a minute, so to 5 a test."""
    response = await client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return session_token_in(response)


def session_token_in(response: Response) -> str:
    """The token of the session whose cookie the answer sets; fails when it sets none."""
    token = session_cookie_in(response)
    assert token, f"the answer sets no session cookie: {response.headers.get_list('set-cookie')}"
    return token


def session_cookie_in(response: Response) -> str | None:
    """The value the answer sets the session cookie to: None when it sets none, "" when it drops it."""
    for header in response.headers.get_list("set-cookie"):
        name, _, rest = header.partition("=")
        if name.strip() == COOKIE_NAME:
            return rest.split(";", 1)[0].strip().strip('"')
    return None


def auth_header(token: str) -> dict[str, str]:
    """The header that carries the session whose token this is, as the browser sends its cookie."""
    return {"Cookie": f"{COOKIE_NAME}={token}"}


def token_of(headers: dict[str, str]) -> str:
    """The session's token in a header `auth_header` or `signed_in` made."""
    return headers["Cookie"].removeprefix(f"{COOKIE_NAME}=")


_client_addresses = count(1)


def from_elsewhere(client: WikiClient) -> AsyncClient:
    """A client of the same wiki at a client address nobody used before: one address may ask a route 5 times a minute."""
    high, low = divmod(next(_client_addresses), 256)
    transport = ASGITransport(app=client.app, client=(f"10.{high}.{low}.1", 50000))
    return AsyncClient(transport=transport, base_url="http://test", headers=OWN_ORIGIN)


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


async def signed_in_first_system_administrator(client: AsyncClient) -> tuple[dict, str]:
    """The wiki's first user, who administers it, signed in. Returns the user and their token."""
    user = await add_first_system_administrator(client, "first@example.com")
    return user, await login(client, "first@example.com")


async def signed_in_system_administrator(client: AsyncClient, email: str) -> tuple[dict, str]:
    """A further system administrator, signed in. Returns the user and their token."""
    user = await add_system_administrator(client, email)
    return user, await login(client, email)


async def set_active(client: AsyncClient, token: str, user_id: str, is_active: bool) -> None:
    resp = await client.patch(f"/users/{user_id}", headers=auth_header(token), json={"is_active": is_active})
    assert resp.status_code == 200, resp.text


def as_json(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


async def execute_sql(client: WikiClient, sql: str) -> None:
    async with client.sessions() as db:
        await db.execute(text(sql))
        await db.commit()


async def sign_in_with_password(client: AsyncClient, email: str, password: str):
    return await client.post("/auth/token", data={"username": email, "password": password})
