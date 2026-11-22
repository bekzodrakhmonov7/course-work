"""Fixtures shared by the backend tests.

Every test that touches the database runs on Postgres with pgvector: by
default the one `docker compose up -d --wait` starts, in a database of its own
(`course_work_test`, created on first use) so the development data is never
touched. Each test works in a throwaway schema. Set WIKI_TEST_DATABASE_URL to
use another Postgres.

Settings are fixed here rather than read from the developer's `.env`:
environment variables win over the file.
"""

import os
import uuid

TEST_DATABASE_URL = os.environ.get(
    "WIKI_TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/course_work_test"
).replace("postgresql://", "postgresql+asyncpg://", 1)

os.environ["WIKI_DATABASE_URL"] = TEST_DATABASE_URL
os.environ["WIKI_JWT_SECRET_KEY"] = "a" * 64
os.environ["WIKI_PUBLIC_URL"] = "https://wiki.example.test"
# One on-premises and one cloud provider; the tests put fakes in place of their models (`tests.fakes.FakeProviders`).
os.environ["WIKI_PROVIDERS_FILE"] = os.path.join(os.path.dirname(__file__), "providers.toml")

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from course_work.database import ENGINE_OPTIONS, Base
from course_work.deps import attachment_limits
from course_work.models import Hub, User
from course_work.services.attachments import Attachments
from course_work.services.indexing import IndexingWorker
from course_work.services.pages import Pages
from tests.api import wiki_client
from tests.fakes import Clock, Deferred, FakeProviders, FakeStorageService, make_search_index
from tests.wiki import Wiki

# Every test fails when it opens a connection other than to the database and the local addresses.
pytest_plugins = ["pytester", "tests.connection_guard"]

_test_database_ready = False


async def _ensure_test_database() -> None:
    """Create the test database and its pgvector extension once per run; fail if Postgres is not there."""
    global _test_database_ready
    if _test_database_ready:
        return
    url = make_url(TEST_DATABASE_URL)
    server = dict(host=url.host, port=url.port, user=url.username, password=url.password)
    failure = None
    try:
        connection = await asyncpg.connect(**server, database="postgres")
        try:
            if not await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database):
                await connection.execute(f'CREATE DATABASE "{url.database}"')
        finally:
            await connection.close()
        connection = await asyncpg.connect(**server, database=url.database)
        try:
            await connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        finally:
            await connection.close()
    except (OSError, asyncpg.PostgresError) as error:
        failure = f"{type(error).__name__}: {error}"
    if failure:
        pytest.fail(
            f"The tests need Postgres with pgvector at {url.render_as_string(hide_password=True)}, "
            f"and it could not be used ({failure}). Start it with: docker compose up -d --wait",
            pytrace=False,
        )
    _test_database_ready = True


@pytest.fixture
async def empty_schema():
    """An engine working in a schema of its own, with nothing in it; the schema is dropped after the test."""
    await _ensure_test_database()
    schema = f"wiki_test_{uuid.uuid4().hex[:12]}"
    admin = create_async_engine(TEST_DATABASE_URL)
    async with admin.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    # `public` stays on the path: the vector type lives there.
    engine = create_async_engine(
        TEST_DATABASE_URL, connect_args={"server_settings": {"search_path": f"{schema},public"}}, **ENGINE_OPTIONS
    )
    try:
        yield engine
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


@pytest.fixture
async def sessions(empty_schema):
    """A session factory over the wiki's tables, empty."""
    async with empty_schema.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return async_sessionmaker(empty_schema, expire_on_commit=False)


@pytest.fixture
async def client(sessions):
    """The wiki's HTTP API with no users yet. A test file that needs it built otherwise defines its own."""
    async with wiki_client(sessions) as test_client:
        yield test_client


@pytest.fixture
def mailer(client):
    """What the wiki behind `client` emailed: `mailer.sent`."""
    return client.mailer


@pytest.fixture
def clock(client):
    """The clock of the wiki behind `client`."""
    return client.clock


@pytest.fixture
async def wiki(sessions):
    storage = FakeStorageService()
    clock = Clock()
    deferred = Deferred()
    providers = FakeProviders(sessions)
    search_index = make_search_index(sessions, storage=storage, providers=providers)
    async with sessions() as session:
        author = User(email="author@example.com", password_hash="x", full_name="Author")
        hub = Hub(name="Hub")
        session.add_all([author, hub])
        await session.commit()
        attachments = Attachments(
            session,
            storage=storage,
            defer=deferred,
            limits=attachment_limits(),
            now=clock,
        )
        yield Wiki(
            pages=Pages(session, attachments=attachments, now=clock),
            attachments=attachments,
            author=author,
            hub_id=hub.id,
            storage=storage,
            clock=clock,
            deferred=deferred,
            search_index=search_index,
            providers=providers,
            worker=IndexingWorker(session_factory=sessions, search_index=search_index, now=clock),
            sessions=sessions,
            session=session,
        )
