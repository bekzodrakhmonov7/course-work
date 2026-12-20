"""A connection of the wiki told to verify the database never falls back to clear text (ADR-0029).

An installation tells every container that connects to the database, in its environment, to connect over TLS and to
check the database's certificate (compose.production.yaml; tests/test_deployment.py holds the file to it). Here the
same is told to the wiki's own way of connecting, against the tests' database, which speaks no TLS: it must refuse,
not connect without.
"""

import os

import certifi
import pytest
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from course_work.config import asyncpg_url
from course_work.database import ENGINE_OPTIONS

# The tests' database server, as its superuser, in the database every server has.
SERVER = make_url(asyncpg_url(os.environ["WIKI_SUPERUSER_DATABASE_URL"])).set(database="postgres")


async def _connects() -> bool:
    engine = create_async_engine(SERVER, **ENGINE_OPTIONS)
    try:
        async with engine.connect() as connection:
            return (await connection.execute(text("SELECT 1"))).scalar() == 1
    finally:
        await engine.dispose()


@pytest.mark.parametrize("mode", ["verify-full", "require"])
async def test_told_to_connect_over_tls_the_wiki_refuses_a_database_that_speaks_none(monkeypatch, mode):
    # Told nothing, it connects: the database is there, and what follows is the telling's doing.
    assert await _connects()
    monkeypatch.setenv("PGSSLMODE", mode)
    # Any authority: the database is asked for TLS before a certificate is looked at.
    monkeypatch.setenv("PGSSLROOTCERT", certifi.where())

    with pytest.raises(ConnectionError, match="rejected SSL upgrade"):
        await _connects()
