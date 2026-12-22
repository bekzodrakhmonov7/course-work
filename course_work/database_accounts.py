"""Create the wiki's database accounts and hand its database to the owner's (SR-04, SR-09, docs/adr/0021).

    uv run python -m course_work.database_accounts

Run once per installation, before the first `alembic upgrade head`, as the superuser of `WIKI_SUPERUSER_DATABASE_URL`;
running it again changes nothing but the passwords, which it sets to those of the URLs. It:

- creates the login accounts `wiki_owner`, `wiki_api`, `wiki_worker` and `wiki_expirer`, with the passwords of
  `WIKI_OWNER_DATABASE_URL`, `WIKI_DATABASE_URL`, `WIKI_WORKER_DATABASE_URL` and `WIKI_EXPIRER_DATABASE_URL`; none is a
  superuser or may pass by row-level security;
- creates the role `wiki_upkeep`, which nobody logs in as and the API may switch to (`course_work.database.upkeep`);
- creates the database if it is missing, with pgvector, and makes `wiki_owner` its owner and the owner of everything
  in its schema `public` that is not pgvector's: the tables of a database the migrations built as the superuser
  before the accounts existed included.

The grants and the rules of each table are the migrations' (0051 and every later one that adds a table).
"""

import asyncio
import sys

import asyncpg
from sqlalchemy.engine import make_url

from course_work.config import get_settings

OWNER, API, WORKER, EXPIRER, UPKEEP = "wiki_owner", "wiki_api", "wiki_worker", "wiki_expirer", "wiki_upkeep"
LOGINS = {OWNER: "owner", API: "api", WORKER: "worker", EXPIRER: "expirer"}

# Everything in `public` the owner should own: tables, sequences, views, functions and types, but not pgvector's.
_HAND_OVER = f"""
DO $$
DECLARE
    item record;
BEGIN
    FOR item IN
        SELECT format('ALTER %s %s OWNER TO {OWNER}',
                      CASE c.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW'
                                     ELSE 'TABLE' END,
                      c.oid::regclass) AS statement
        FROM pg_class c
        WHERE c.relnamespace = 'public'::regnamespace
          AND c.relkind IN ('r', 'p', 'S', 'v', 'm')
          AND c.relowner <> '{OWNER}'::regrole
          AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid
                          AND d.deptype = 'e')
          -- A sequence owned by a column goes with its table.
          AND NOT (c.relkind = 'S' AND EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_class'::regclass
                                              AND d.objid = c.oid AND d.deptype IN ('a', 'i')))
        UNION ALL
        SELECT format('ALTER FUNCTION %s OWNER TO {OWNER}', p.oid::regprocedure)
        FROM pg_proc p
        WHERE p.pronamespace = 'public'::regnamespace
          AND p.proowner <> '{OWNER}'::regrole
          AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_proc'::regclass AND d.objid = p.oid
                          AND d.deptype = 'e')
        UNION ALL
        SELECT format('ALTER TYPE %s OWNER TO {OWNER}', t.oid::regtype)
        FROM pg_type t
        WHERE t.typnamespace = 'public'::regnamespace
          AND t.typtype IN ('e', 'd')
          AND t.typowner <> '{OWNER}'::regrole
          AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_type'::regclass AND d.objid = t.oid
                          AND d.deptype = 'e')
    LOOP
        EXECUTE item.statement;
    END LOOP;
END
$$
"""


def _server(url: str) -> dict:
    parsed = make_url(url)
    return dict(host=parsed.host, port=parsed.port, user=parsed.username, password=parsed.password)


def _password_of(account: str) -> str:
    url = make_url(get_settings().url_of(LOGINS[account]))
    if url.username != account:
        raise SystemExit(f"The URL of {account} names the user {url.username!r}; it must name {account!r}.")
    if not url.password:
        raise SystemExit(f"The URL of {account} carries no password.")
    return url.password


# Until the transaction ends, the database's log gets no statement: not one that fails, is slow, or is a change of
# the structure. Only a superuser may set these, which the caller of `create_accounts` is.
KEEP_THE_STATEMENT_OUT_OF_THE_LOG = (
    "SET LOCAL log_min_error_statement = 'panic'; SET LOCAL log_statement = 'none'; "
    "SET LOCAL log_min_duration_statement = -1; SET LOCAL log_min_duration_sample = -1"
)


async def create_accounts(connection: asyncpg.Connection, passwords: dict[str, str]) -> None:
    """Create or update the accounts on the cluster `connection` reaches, as its superuser. Roles belong to the whole
    cluster, not to one database: whatever databases share it share them."""
    for account, password in passwords.items():
        exists = await connection.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", account)
        verb = "ALTER" if exists else "CREATE"
        quoted = password.replace("'", "''")
        # The statement holds the password, and the database writes a statement to its log when it fails, when it is
        # slow or when statements are logged: for this one it is told to write none (docs/log-inventory.md).
        async with connection.transaction():
            await connection.execute(KEEP_THE_STATEMENT_OUT_OF_THE_LOG)
            await connection.execute(
                f"{verb} ROLE {account} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEROLE PASSWORD '{quoted}'"
            )
    if not await connection.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", UPKEEP):
        await connection.execute(f"CREATE ROLE {UPKEEP} NOLOGIN NOSUPERUSER NOBYPASSRLS")
    # The API may switch to it (SET) but holds none of its rights without switching (INHERIT FALSE).
    await connection.execute(f"GRANT {UPKEEP} TO {API} WITH INHERIT FALSE, SET TRUE")


async def hand_over(connection: asyncpg.Connection) -> None:
    """Make `wiki_owner` the owner of the database `connection` is in and of what its schema `public` holds."""
    database = await connection.fetchval("SELECT current_database()")
    await connection.execute(f'ALTER DATABASE "{database}" OWNER TO {OWNER}')
    await connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
    await connection.execute(f"GRANT USAGE, CREATE ON SCHEMA public TO {OWNER}")
    # No running account makes temporary tables: one named like a table could stand in for it.
    await connection.execute(f'REVOKE TEMPORARY ON DATABASE "{database}" FROM PUBLIC')
    await connection.execute(_HAND_OVER)


async def _main() -> None:
    settings = get_settings()
    passwords = {account: _password_of(account) for account in LOGINS}
    superuser = settings.url_of("superuser")
    database = make_url(settings.url_of("owner")).database
    connection = await asyncpg.connect(**_server(superuser), database="postgres")
    try:
        await create_accounts(connection, passwords)
        if not await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", database):
            await connection.execute(f'CREATE DATABASE "{database}" OWNER {OWNER}')
    finally:
        await connection.close()
    connection = await asyncpg.connect(**_server(superuser), database=database)
    try:
        await hand_over(connection)
    finally:
        await connection.close()
    print(f"The accounts are ready and {OWNER} owns {database}. Next: uv run alembic upgrade head", file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(_main())
