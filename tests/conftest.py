"""Fixtures shared by the tests of the pages and attachments interfaces.

Every test using them runs on in-memory SQLite. Set WIKI_TEST_DATABASE_URL to a
Postgres database with the pgvector extension available to run them there as
well; each run works in a throwaway schema.
"""

import os
import uuid

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

os.environ.setdefault("WIKI_JWT_SECRET_KEY", "a" * 64)

from course_work.database import Base
from course_work.models import Hub, User
from course_work.services.attachments import Attachments
from course_work.services.pages import Pages
from tests.fakes import Deferred, FakeStorageService, make_search_index
from tests.wiki import Wiki


@pytest.fixture(params=["sqlite", "postgres"])
async def sessions(request):
    if request.param == "sqlite":
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        # Deleting a page relies on ON DELETE CASCADE, which SQLite applies only when asked.
        @event.listens_for(engine.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
        await engine.dispose()
        return

    url = os.environ.get("WIKI_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set WIKI_TEST_DATABASE_URL to run against Postgres with pgvector")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    schema = f"wiki_test_{uuid.uuid4().hex[:12]}"
    admin = create_async_engine(url)
    async with admin.begin() as connection:
        await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": f"{schema},public,extensions"}}
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


@pytest.fixture
async def wiki(sessions):
    storage = FakeStorageService()
    deferred = Deferred()
    search_index = make_search_index(sessions, storage=storage)
    async with sessions() as session:
        author = User(email="author@example.com", password_hash="x", full_name="Author")
        hub = Hub(name="Hub")
        session.add_all([author, hub])
        await session.commit()
        attachments = Attachments(
            session, search_index=search_index, storage=lambda: storage, defer=deferred
        )
        yield Wiki(
            pages=Pages(session, search_index=search_index, attachments=attachments, defer=deferred),
            attachments=attachments,
            author=author,
            hub_id=hub.id,
            storage=storage,
            deferred=deferred,
            search_index=search_index,
            sessions=sessions,
            session=session,
        )
