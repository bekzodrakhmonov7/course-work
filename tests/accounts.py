"""The database accounts the tests connect as (docs/adr/0021).

Each test gets a database of its own, copied from a template the migrations built (tests/conftest.py). The `sessions`
fixture connects to it as `wiki_owner`, who owns the tables and whom no rule binds: the test arranges and inspects
through it. The wiki under test connects as the accounts it uses for real: `sessions_as(sessions, "api")`, "worker" and
"expirer" give their session factories over the same database.
"""

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

# Imports nothing of the wiki: tests/conftest.py uses it before it fixes the settings.

# The development passwords of compose.development.yaml's cluster; `course_work.database_accounts` sets them.
PASSWORDS = {"wiki_owner": "wiki_owner", "wiki_api": "wiki_api", "wiki_worker": "wiki_worker", "wiki_expirer": "wiki_expirer"}
ACCOUNTS = {"owner": "wiki_owner", "api": "wiki_api", "worker": "wiki_worker", "expirer": "wiki_expirer"}


def url_as(url, account: str):
    """`url` with the user and password of the account "owner", "api", "worker" or "expirer"."""
    role = ACCOUNTS[account]
    return make_url(url).set(username=role, password=PASSWORDS[role])


def sessions_as(sessions: async_sessionmaker, account: str) -> async_sessionmaker:
    """A session factory over the database of `sessions`, connected as `account`. Disposed with that database."""
    made: dict[str, async_sessionmaker] = sessions.__dict__.setdefault("_accounts", {})
    if account == "owner":
        return sessions
    if account not in made:
        from course_work.database import ENGINE_OPTIONS

        engine = sessions.kw["bind"]
        made[account] = async_sessionmaker(
            create_async_engine(url_as(engine.url, account), **ENGINE_OPTIONS), expire_on_commit=False
        )
    return made[account]


def engines_of(sessions: async_sessionmaker) -> list[AsyncEngine]:
    """Every engine made over the database of `sessions`, its own included."""
    return [sessions.kw["bind"], *(made.kw["bind"] for made in sessions.__dict__.get("_accounts", {}).values())]
