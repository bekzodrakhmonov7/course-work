from collections.abc import AsyncIterator
import ssl

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from course_work.config import get_settings


class Base(DeclarativeBase):
    pass


def _engine_options() -> tuple[object, dict[str, object]]:
    settings = get_settings()
    url = make_url(settings.sqlalchemy_database_url)
    ssl_mode = url.query.get("sslmode") or url.query.get("ssl")
    connect_args: dict[str, object] = {}
    if ssl_mode in {"require", "true"}:
        ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ssl_context
        url = url.difference_update_query(["sslmode", "ssl"])
    elif ssl_mode in {"verify-ca", "verify-full"}:
        ssl_context = ssl.create_default_context(cafile=settings.database_ca_cert_path)
        ssl_context.check_hostname = ssl_mode == "verify-full"
        connect_args["ssl"] = ssl_context
        url = url.difference_update_query(["sslmode", "ssl"])
    return url, connect_args


engine_url, engine_connect_args = _engine_options()
engine = create_async_engine(engine_url, connect_args=engine_connect_args, pool_pre_ping=True)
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
