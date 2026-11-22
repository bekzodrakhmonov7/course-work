from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from course_work.config import get_settings


class Base(DeclarativeBase):
    pass


# A database error logs no bound parameters: they may hold a question or an answer.
ENGINE_OPTIONS = {"pool_pre_ping": True, "hide_parameters": True}

engine = create_async_engine(get_settings().sqlalchemy_database_url, **ENGINE_OPTIONS)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

# pgvector type registration: pgvector.sqlalchemy.Vector handles serialization
# via bind/result processors, so ORM INSERTs and UPDATEs work out of the box.
# For raw text() queries that pass vectors as parameters (e.g. distance search
# with the <=> operator), use pgvector.Vector._to_db() to produce the canonical
# text representation.  The pgvector asyncpg binary codec is not registered
# here, so raw SQL parameters are sent as text and parsed by Postgres.


async def get_session() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        yield session
