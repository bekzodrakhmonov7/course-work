"""Fixtures shared by the backend tests.

Every test that touches the database runs on Postgres with pgvector: by default the one `docker compose -f compose.development.yaml up -d --wait`
starts. Set WIKI_TEST_DATABASE_URL (a superuser's) to use another Postgres; the development data is never touched.

The wiki's database accounts (docs/adr/0021) are made on the cluster once, as `course_work.database_accounts` makes
them. Once per run the migrations build a template database as the owner, rules and grants included; each test gets a
copy of it (`sessions`), dropped afterwards, and the wiki under test connects to it under the accounts it really uses
(tests/accounts.py). The tests of the migrations themselves work in throwaway schemas of `course_work_test`
(`empty_schema`).

Settings are fixed here rather than read from the developer's `.env`:
environment variables win over the file.
"""

import asyncio
import base64
import os
import uuid
from pathlib import Path

TEST_DATABASE_URL = os.environ.get(
    "WIKI_TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/course_work_test"
).replace("postgresql://", "postgresql+asyncpg://", 1)

from sqlalchemy.engine import make_url  # noqa: E402

from tests.accounts import url_as  # noqa: E402

for _variable, _account in (
    ("WIKI_DATABASE_URL", "api"),
    ("WIKI_WORKER_DATABASE_URL", "worker"),
    ("WIKI_EXPIRER_DATABASE_URL", "expirer"),
    ("WIKI_OWNER_DATABASE_URL", "owner"),
):
    os.environ[_variable] = url_as(TEST_DATABASE_URL, _account).render_as_string(hide_password=False)
os.environ["WIKI_SUPERUSER_DATABASE_URL"] = TEST_DATABASE_URL
# One data key, numbered 1 (tests/data_keys.py).
os.environ["WIKI_DATA_KEYS"] = "1 " + base64.b64encode(b"a data key of the tests: 32 byte").decode()
os.environ["WIKI_PUBLIC_URL"] = "https://wiki.example.test"
# One on-premises and one cloud provider; the tests put fakes in place of their models (`tests.fakes.FakeProviders`).
os.environ["WIKI_PROVIDERS_FILE"] = os.path.join(os.path.dirname(__file__), "providers.toml")

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from course_work.config import get_settings  # noqa: E402
from course_work.database import ENGINE_OPTIONS  # noqa: E402
from course_work.services.ai.registry import import_file  # noqa: E402
from course_work.database_accounts import create_accounts, hand_over  # noqa: E402
from course_work.deps import attachment_limits  # noqa: E402
from course_work.models import Hub, HubMembership, HubRole, User  # noqa: E402
from course_work.services.attachments import Attachments  # noqa: E402
from course_work.services.indexing import IndexingWorker  # noqa: E402
from course_work.services.pages import Pages  # noqa: E402
from tests.accounts import PASSWORDS, engines_of  # noqa: E402
from tests.api import wiki_client  # noqa: E402
from tests.fakes import Clock, Deferred, FakeProviders, FakeStorageService, make_search_index  # noqa: E402
from tests.wiki import Wiki  # noqa: E402

# Every test fails when it opens a connection other than to the database and the local addresses.
pytest_plugins = ["pytester", "tests.connection_guard"]

# The template of this run, dropped when the run ends (`pytest_sessionfinish`); the process id keeps two runs at once
# on one cluster apart.
TEMPLATE = f"course_work_test_template_{os.getpid()}"

_test_database_ready = False


def _server() -> dict:
    url = make_url(TEST_DATABASE_URL)
    return dict(host=url.host, port=url.port, user=url.username, password=url.password)


async def _build_template() -> None:
    """The template every test's database is copied from: the accounts' database as the migrations leave it."""
    connection = await asyncpg.connect(**_server(), database="postgres")
    try:
        await connection.execute(f'DROP DATABASE IF EXISTS "{TEMPLATE}" WITH (FORCE)')
        await connection.execute(f'CREATE DATABASE "{TEMPLATE}" OWNER wiki_owner')
    finally:
        await connection.close()
    connection = await asyncpg.connect(**_server(), database=TEMPLATE)
    try:
        await hand_over(connection)
    finally:
        await connection.close()

    owner = create_async_engine(url_as(make_url(TEST_DATABASE_URL).set(database=TEMPLATE), "owner"))
    try:
        async with owner.begin() as connection:

            def migrate(sync_connection) -> None:
                config = Config("alembic.ini")
                config.attributes["connection"] = sync_connection
                command.upgrade(config, "head")

            await connection.run_sync(migrate)
        # The registry as the api imports it on its first start: the providers of tests/providers.toml (ADR-0027).
        async with AsyncSession(owner) as session:
            await import_file(session, Path(os.environ["WIKI_PROVIDERS_FILE"]), get_settings().required_data_keys())
            await session.commit()
    finally:
        await owner.dispose()


async def _accounts_sign_in() -> bool:
    """Whether every account signs in with the tests' password and the API may become `wiki_upkeep`."""
    for role, password in PASSWORDS.items():
        try:
            connection = await asyncpg.connect(**{**_server(), "user": role, "password": password}, database="postgres")
        except (OSError, asyncpg.PostgresError):
            return False
        try:
            if role == "wiki_api" and not await connection.fetchval("SELECT pg_has_role('wiki_upkeep', 'SET')"):
                return False
        except asyncpg.PostgresError:
            return False
        finally:
            await connection.close()
    return True


async def _ensure_test_database() -> None:
    """Make the accounts, `course_work_test` with pgvector and this run's template once; fail if Postgres is not
    there."""
    global _test_database_ready
    if _test_database_ready:
        return
    url = make_url(TEST_DATABASE_URL)
    failure = None
    try:
        connection = await asyncpg.connect(**_server(), database="postgres")
        try:
            # Roles belong to the whole cluster: made, or their passwords set, only when an account cannot sign in
            # with the tests' password, and one run at a time.
            if not await _accounts_sign_in():
                await connection.execute("SELECT pg_advisory_lock(210051)")
                try:
                    await create_accounts(connection, PASSWORDS)
                finally:
                    await connection.execute("SELECT pg_advisory_unlock(210051)")
            if not await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database):
                await connection.execute(f'CREATE DATABASE "{url.database}"')
        finally:
            await connection.close()
        connection = await asyncpg.connect(**_server(), database=url.database)
        try:
            await connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        finally:
            await connection.close()
        await _build_template()
    except (OSError, asyncpg.PostgresError) as error:
        failure = f"{type(error).__name__}: {error}"
    if failure:
        pytest.fail(
            f"The tests need Postgres with pgvector at {url.render_as_string(hide_password=True)}, "
            f"and it could not be used ({failure}). Start it with: docker compose -f compose.development.yaml up -d --wait",
            pytrace=False,
        )
    _test_database_ready = True


def pytest_sessionfinish(session, exitstatus) -> None:
    if not _test_database_ready:
        return

    async def drop() -> None:
        connection = await asyncpg.connect(**_server(), database="postgres")
        try:
            await connection.execute(f'DROP DATABASE IF EXISTS "{TEMPLATE}" WITH (FORCE)')
        finally:
            await connection.close()

    asyncio.run(drop())


@pytest.fixture
async def empty_schema():
    """An engine working in a schema of its own of `course_work_test`, as the superuser, with nothing in it; the
    schema is dropped after the test."""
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
async def sessions():
    """A session factory over a database of the test's own, as the migrations build it and empty, connected as its
    owner: for arranging and inspecting. The wiki under test connects to it as its accounts (tests/accounts.py)."""
    await _ensure_test_database()
    database = f"wiki_test_{uuid.uuid4().hex[:12]}"
    connection = await asyncpg.connect(**_server(), database="postgres")
    try:
        await connection.execute(f'CREATE DATABASE "{database}" TEMPLATE "{TEMPLATE}" OWNER wiki_owner')
        # The rights on a database are not copied from its template; `database_accounts` revokes this one.
        await connection.execute(f'REVOKE TEMPORARY ON DATABASE "{database}" FROM PUBLIC')
    finally:
        await connection.close()
    owner = create_async_engine(url_as(make_url(TEST_DATABASE_URL).set(database=database), "owner"), **ENGINE_OPTIONS)
    factory = async_sessionmaker(owner, expire_on_commit=False)
    try:
        yield factory
    finally:
        for engine in engines_of(factory):
            await engine.dispose()
        connection = await asyncpg.connect(**_server(), database="postgres")
        try:
            await connection.execute(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)')
        finally:
            await connection.close()


@pytest.fixture
async def asker(sessions):
    """A member of the hub "Handbook"; returns (the hub, the member)."""
    async with sessions() as session:
        hub, user = Hub(name="Handbook"), User(email="asker@example.com", password_hash="x")
        session.add_all([hub, user])
        await session.flush()
        session.add(HubMembership(hub_id=hub.id, user_id=user.id, role=HubRole.viewer))
        await session.commit()
    return hub, user


@pytest.fixture
async def client(sessions):
    """The wiki's HTTP API with no users yet. A test file that needs it built otherwise defines its own."""
    async with wiki_client(sessions) as test_client:
        yield test_client


@pytest.fixture
def fake_storage(client):
    """The storage of the wiki behind `client`, to watch or make fail."""
    return client.storage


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
