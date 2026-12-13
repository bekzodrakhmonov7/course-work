"""The database: one engine per database account, and the two things every transaction may tell the database about
itself (docs/adr/0021).

Each part of the wiki connects under an account of its own, bound by row-level security (SR-04, SR-09): the API as
`wiki_api`, the indexing worker as `wiki_worker`, the removal of expired question records as `wiki_expirer`. The
migrations and the wiki's own commands connect as `wiki_owner`, who owns the tables.

- **Who asks.** A session of the API acting for a signed-in person says so with `act_for`; from then on each of its
  transactions starts by telling the database (`wiki.asker`), and the rules of the hubs' tables admit only what that
  person's memberships open. A transaction that names nobody sees no hub's content at all.
- **Where the question is asked.** The search for a question's passages also says in which of the asker's chat
  sessions it is asked (`asking_in`, `wiki.chat_session`): the rule of the passages admits only those of that chat
  session's hub, so a member of two hubs never gets the other hub's passages, whatever the application's filter says
  (SR-04). A search that names no chat session finds no passage.
- **Upkeep.** A few acts of the wiki cross hubs without anyone's membership: a system administrator archiving a hub
  or asking for a rebuild, the usage summed over every hub, deleted pages erased once their time is up, the versions a
  person saved listed for the export of their data. Each does it
  inside `upkeep`, which switches its transaction to the role `wiki_upkeep` and back. The places that may are listed
  in `UPKEEP_CALLERS` and a test holds the code to them.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache
from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session

from course_work.config import get_settings


class Base(DeclarativeBase):
    pass


# A database error logs no bound parameters: they may hold a question or an answer.
ENGINE_OPTIONS = {"pool_pre_ping": True, "hide_parameters": True}

engine = create_async_engine(get_settings().sqlalchemy_database_url, **ENGINE_OPTIONS)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


@cache
def sessions_of(account: str) -> async_sessionmaker[AsyncSession]:
    """The session factory of a database account other than the API's: "worker", "expirer" or "owner"."""
    if account == "api":
        return AsyncSessionLocal
    return async_sessionmaker(create_async_engine(get_settings().url_of(account), **ENGINE_OPTIONS), expire_on_commit=False)

# pgvector type registration: pgvector.sqlalchemy.Vector handles serialization
# via bind/result processors, so ORM INSERTs and UPDATEs work out of the box.
# For raw text() queries that pass vectors as parameters (e.g. distance search
# with the <=> operator), use pgvector.Vector._to_db() to produce the canonical
# text representation.  The pgvector asyncpg binary codec is not registered
# here, so raw SQL parameters are sent as text and parsed by Postgres.


async def get_session() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        yield session


class UnboundAccount(RuntimeError):
    """The wiki was started on a database account its rules do not bind."""


async def refuse_an_unbound_account(sessions: async_sessionmaker[AsyncSession]) -> None:
    """Raise UnboundAccount when `sessions` connect as a superuser, an account that passes by row-level security, or
    the owner of a table or a member of its role: no rule would hold it back (SR-04). The API and the worker ask this when they start."""
    async with sessions() as session:
        account, unbound = (
            await session.execute(
                text(
                    # Owning a table counts for whoever has the owner's rights or may become the owner.
                    "SELECT current_user, rolsuper OR rolbypassrls OR EXISTS (SELECT 1 FROM pg_class c"
                    " WHERE c.relnamespace = current_schema()::regnamespace"
                    " AND (pg_has_role(r.oid, c.relowner, 'USAGE') OR pg_has_role(r.oid, c.relowner, 'SET')))"
                    " FROM pg_roles r WHERE r.rolname = current_user"
                )
            )
        ).one()
    if unbound:
        raise UnboundAccount(
            f"The database account {account!r} is a superuser, passes by row-level security or owns the tables. "
            "Connect as the wiki's own accounts (docs/adr/0021): uv run python -m course_work.database_accounts"
        )


# ----- who asks, and where -----

_ASKER = "wiki_asker"
_CHAT_SESSION = "wiki_chat_session"


async def act_for(session: AsyncSession, user_id: UUID) -> None:
    """From now on `session` acts for the user `user_id`: this transaction and every later one tells the database so."""
    session.sync_session.info[_ASKER] = user_id
    if session.in_transaction():
        await session.execute(_tell_asker(user_id))


def asker_of(session: AsyncSession) -> UUID | None:
    """Whom `session` acts for (`act_for`), if anyone."""
    return session.sync_session.info.get(_ASKER)


async def asking_in(session: AsyncSession, chat_session_id: UUID) -> None:
    """From now on `session` searches for a question asked in the chat session `chat_session_id`: this transaction and
    every later one tells the database so, and only passages of that chat session's hub are found."""
    session.sync_session.info[_CHAT_SESSION] = chat_session_id
    if session.in_transaction():
        await session.execute(_tell_chat_session(chat_session_id))


def _tell_asker(user_id: UUID):
    # Local to the transaction: a pooled connection never carries it to the next borrower.
    return text("SELECT set_config('wiki.asker', :asker, true)").bindparams(asker=str(user_id))


def _tell_chat_session(chat_session_id: UUID):
    return text("SELECT set_config('wiki.chat_session', :chat_session, true)").bindparams(
        chat_session=str(chat_session_id)
    )


@event.listens_for(Session, "after_begin")
def _told_at_begin(session: Session, transaction, connection) -> None:
    user_id = session.info.get(_ASKER)
    if user_id is not None:
        connection.execute(_tell_asker(user_id))
    chat_session_id = session.info.get(_CHAT_SESSION)
    if chat_session_id is not None:
        connection.execute(_tell_chat_session(chat_session_id))


# ----- upkeep -----

# The functions that may enter `upkeep`, as "module:function" (tests/test_database_accounts.py holds the code to them).
UPKEEP_CALLERS = frozenset(
    {
        "course_work.archived_hubs:archive_hub",
        "course_work.archived_hubs:bring_hub_back",
        "course_work.routers.admin:admin_reindex",
        "course_work.routers.admin:indexing_overview",
        "course_work.routers.admin:hurry_indexing",
        "course_work.services.switching_providers:switch_on",
        # Which model made each hub's passages, so that none a hub keeps is removed from the registry.
        "course_work.services.ai.registering:_hubs_using",
        "course_work.services.at_start:at_start",
        "course_work.services.pages._lifecycle:_erase_past_their_time",
        "course_work.services.personal_data:_versions_saved_by",
        "course_work.services.usage:tokens_today",
        "course_work.services.usage:usage",
    }
)


@asynccontextmanager
async def upkeep(session: AsyncSession) -> AsyncIterator[None]:
    """Within the block the transaction of `session` acts as `wiki_upkeep`, which reads the structure of every hub (not
    passages, chats or question records' text beyond token counts) and writes only indexing work and expired pages.
    What was pending is written first, under the session's own account; what the block adds is written before it ends.

    Outside the API, on an account that cannot become `wiki_upkeep` (the worker's, the owner's), the block changes
    nothing: those accounts' own rules let them do the same.
    """
    await session.flush()
    can = (await session.execute(text("SELECT pg_has_role(current_user, 'wiki_upkeep', 'SET')"))).scalar()
    if not can:
        yield
        await session.flush()
        return
    await session.execute(text("SET LOCAL ROLE wiki_upkeep"))
    transaction = session.sync_session.get_transaction()
    # Raised out of the block, the role stays until the transaction ends. A block that commits ends it with the
    # transaction: what follows the commit, in the block or after, is the session's own account again.
    yield
    await session.flush()
    if session.sync_session.get_transaction() is transaction:
        await session.execute(text("SET LOCAL ROLE NONE"))
