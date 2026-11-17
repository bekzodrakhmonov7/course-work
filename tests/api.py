"""The wiki's API for tests that go through HTTP: a client, and users to sign in with.

`wiki_client` builds the application over the test database with fakes at its
seams. The `add_*` helpers store users directly, the way the `wiki` fixture
does, so a test does not depend on how a person comes to have a user in the
wiki. Every user they store has the password `PASSWORD` and signs in with `login`.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from course_work.bootstrap import bootstrap_starter_hub
from course_work.deps import get_db, get_mailer, get_search_index, get_storage
from course_work.main import create_app
from course_work.models import GlobalRole, User
from course_work.schemas import UserPublic
from course_work.security import hash_password, signed_link_key
from course_work.services.attachments import Attachments
from course_work.services.pages import Pages
from course_work.services.search_index import SearchIndex
from tests.fakes import Deferred, FakeStorageService, RecordingMailer, make_search_index

PASSWORD = "long-secure-password"


class WikiClient(AsyncClient):
    """An HTTP client for the wiki that also knows what the wiki behind it is built on."""

    sessions: async_sessionmaker
    search_index: SearchIndex
    storage: FakeStorageService
    mailer: RecordingMailer


@asynccontextmanager
async def wiki_client(
    sessions: async_sessionmaker, *, storage: FakeStorageService | None = None
) -> AsyncIterator[WikiClient]:
    """The application over the test database, with no users yet.

    The search index is a real one with fakes for Docling, the embedding
    provider and storage, so background syncs stay inside the test and a page
    created over HTTP is searchable by the time the request returns.
    """

    async def override_get_db():
        async with sessions() as session:
            yield session

    storage = storage or FakeStorageService()
    search_index = make_search_index(sessions, storage=storage)
    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_search_index] = lambda: search_index
    app.dependency_overrides[get_storage] = lambda: storage
    # Email is recorded, never sent: read it from `client.mailer.sent`.
    mailer = RecordingMailer()
    app.dependency_overrides[get_mailer] = lambda: mailer
    # The limiter is shared by every application in the process: without this, limits accumulate across tests.
    app.state.limiter.reset()
    async with WikiClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        client.sessions = sessions
        client.search_index = search_index
        client.storage = storage
        client.mailer = mailer
        yield client


@cache
def _password_hash() -> str:
    """One real hash of `PASSWORD` for every user: hashing costs tens of milliseconds."""
    return hash_password(PASSWORD)


def _new_user(email: str, role: GlobalRole) -> User:
    return User(email=email, password_hash=_password_hash(), full_name=email.split("@")[0], role=role)


async def _add(client: WikiClient, email: str, role: GlobalRole) -> dict:
    async with client.sessions() as session:
        user = _new_user(email, role)
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return _as_the_api_shows(user)


def _as_the_api_shows(user: User) -> dict:
    return UserPublic.model_validate(user).model_dump(mode="json")


async def add_first_system_administrator(client: WikiClient, email: str) -> dict:
    """Store the wiki's first user: a system administrator, with the starter hub and its page.

    The starter page is in the search index when this returns.
    """
    deferred = Deferred()
    async with client.sessions() as session:
        attachments = Attachments(
            session,
            search_index=client.search_index,
            storage=client.storage,
            signing_key=signed_link_key(),
            defer=deferred,
        )
        pages = Pages(session, search_index=client.search_index, attachments=attachments, defer=deferred)
        user = _new_user(email, GlobalRole.admin)
        session.add(user)
        await session.flush()
        starter_page = await bootstrap_starter_hub(session, user, pages)
        assert starter_page is not None, "the wiki already has its starter hub"
        await session.refresh(user)
        shown = _as_the_api_shows(user)
    await deferred.run()
    return shown


async def add_system_administrator(client: WikiClient, email: str) -> dict:
    """Store a further system administrator."""
    return await _add(client, email, GlobalRole.admin)


async def add_user(client: WikiClient, email: str) -> dict:
    """Store an ordinary user: global role `user`, a member of no hub."""
    return await _add(client, email, GlobalRole.user)


async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> str:
    """Sign in over HTTP and return the token. Sign-in is limited to 5 a minute, so to 5 a test."""
    response = await client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
