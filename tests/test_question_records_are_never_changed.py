"""The database itself refuses to change a question record, whoever asks, the superuser every test connects as
included (ADR-0018): an UPDATE or TRUNCATE always fails, a DELETE fails until the record's `kept_until` has passed by
the database's own clock.

Records are made by asking over HTTP; they are changed in plain SQL, as nothing in the wiki does.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.api import WikiClient, add_first_system_administrator, login
from tests.test_chat import add_indexed_page, ask, start_session
from tests.test_question_records import records


async def _a_record(client: WikiClient) -> None:
    await add_first_system_administrator(client, "root@example.com")
    root = await login(client, "root@example.com")
    hub_id, _ = await add_indexed_page(client, root, "Handbook", "handbook text")
    await ask(client, root, await start_session(client, root, hub_id), "handbook text")


async def _run(client: WikiClient, sql: str) -> None:
    async with client.sessions() as db:
        await db.execute(text(sql))
        await db.commit()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE question_records SET answer = 'changed'",
        "UPDATE question_records SET kept_until = now() - interval '1 day'",
        "TRUNCATE question_records",
        "DELETE FROM question_records",
    ],
)
async def test_a_record_within_its_time_is_neither_updated_truncated_nor_deleted(client: WikiClient, sql):
    await _a_record(client)

    with pytest.raises(DBAPIError, match="append-only"):
        await _run(client, sql)

    [record] = await records(client)
    assert record.answer == "Answer [1]."


async def test_a_record_past_its_time_by_the_database_clock_is_deleted_but_still_not_updated(client: WikiClient):
    # Asked so long ago that its time has passed by the database's clock, whatever the wiki's clock says.
    client.clock.pass_(days=-3 * 365)
    await _a_record(client)

    with pytest.raises(DBAPIError, match="append-only"):
        await _run(client, "UPDATE question_records SET answer = 'changed'")
    await _run(client, "DELETE FROM question_records")

    assert await records(client) == []

