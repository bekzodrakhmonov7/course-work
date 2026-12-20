"""Every security event is sent to the log destination, over TLS, and none is lost while it is out of reach
(V16.4.3, docs/adr/0032).

The destination here is a syslog server over TLS on the local address (tests/log_destination.py), which takes only a
client with a certificate of its authority. The events are recorded as the API records them and sent as the worker
sends them, each under its own database account.
"""

import asyncio
import json
import logging
import os
import socket
import ssl
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from course_work import security_events
from course_work.config import Settings
from course_work.models import SecurityEvent, UnsentSecurityEvent
from course_work.security_events import AccessRefusal, EventType, ObjectType, Outcome
from course_work.services import log_destination as sending
from course_work.services.log_destination import (
    LogDestination,
    LogDestinationUnusable,
    keep_sending,
    log_destination,
    send_waiting,
)
from tests.accounts import sessions_as
from tests.log_destination import Authority, FakeLogDestination, folder_of

ROOT = Path(__file__).resolve().parent.parent
WIKI = "wiki.example.test"


@pytest.fixture(scope="module")
def authority() -> Authority:
    return Authority()


def _destination(folder: Path, port: int, host: str = "localhost") -> LogDestination:
    return LogDestination(host=host, port=port, folder=folder, wiki=WIKI)


async def _record(sessions, event_type: EventType = EventType.password_changed, **given) -> None:
    """Record one event as the API does, in a transaction of its own."""
    async with sessions_as(sessions, "api")() as session:
        await security_events.record(session, event_type, **given)
        await session.commit()


async def _waiting(sessions) -> list[int]:
    async with sessions() as session:
        return list(await session.scalars(select(UnsentSecurityEvent.event_id).order_by(UnsentSecurityEvent.event_id)))


async def _events(sessions) -> list[SecurityEvent]:
    async with sessions() as session:
        return list(await session.scalars(select(SecurityEvent).order_by(SecurityEvent.id)))


def _text_of(message: str) -> dict:
    return json.loads(message.split(" - security-event - ", 1)[1])


def _closed_port() -> int:
    """A port of the local address nothing listens on."""
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        return taken.getsockname()[1]


async def test_an_event_waits_from_the_moment_it_is_recorded_and_goes_with_its_act_when_that_is_undone(sessions):
    await _record(sessions)
    async with sessions_as(sessions, "api")() as session:
        await security_events.record(session, EventType.password_changed)
        await session.rollback()

    (event,) = await _events(sessions)
    assert await _waiting(sessions) == [event.id]


async def test_the_worker_sends_each_event_as_its_table_keeps_it_in_order_and_it_no_longer_waits(
    sessions, authority, tmp_path
):
    page = uuid4()
    await _record(sessions, EventType.sign_in_failed, actor_email="who@example.com", outcome=Outcome.failure,
                  source_address="203.0.113.7", details={"reason": security_events.SignInFailure.no_account})
    await _record(sessions, EventType.access_refused, outcome=Outcome.refused, target=(ObjectType.page, page),
                  details={"act": "read_page", "refusal": AccessRefusal.not_signed_in})
    await _record(sessions, EventType.data_key_added, by_operator=True, details={"key_number": 2})
    events = await _events(sessions)

    async with FakeLogDestination(authority, tmp_path / "destination") as destination:
        to = _destination(folder_of(tmp_path / "wiki", authority), destination.port)
        sent = await send_waiting(sessions_as(sessions, "worker"), to.send, WIKI)

    assert sent == 3
    assert [_text_of(message) for message in destination.messages] == [
        {
            "id": event.id,
            "occurred_at": event.occurred_at.isoformat(),
            "event_type": event.event_type.value,
            "actor_id": None,
            "actor_email": event.actor_email,
            "by_operator": event.by_operator,
            "object_type": event.object_type and event.object_type.value,
            "object_id": event.object_id,
            "hub_id": None,
            "outcome": event.outcome.value,
            "source_address": event.source_address,
            "details": event.details,
        }
        for event in events
    ]
    assert _text_of(destination.messages[0])["actor_email"] == "who@example.com"
    assert _text_of(destination.messages[1])["object_id"] == str(page)
    assert _text_of(destination.messages[2])["details"] == {"key_number": 2}
    # Sent, they wait no longer, and the events themselves are as they were.
    assert await _waiting(sessions) == []
    assert [event.id for event in await _events(sessions)] == [event.id for event in events]


async def test_a_message_is_syslog_of_rfc_5424_with_the_events_time_the_wikis_name_and_a_warning_for_what_was_not_done(
    sessions, authority, tmp_path
):
    await _record(sessions, EventType.password_changed)
    await _record(sessions, EventType.sign_in_failed, outcome=Outcome.failure,
                  details={"reason": security_events.SignInFailure.wrong_password})
    done, failed = await _events(sessions)

    async with FakeLogDestination(authority, tmp_path / "destination") as destination:
        to = _destination(folder_of(tmp_path / "wiki", authority), destination.port)
        await send_waiting(sessions_as(sessions, "worker"), to.send, WIKI)

    # Facility 13 (log audit): 13 * 8 + 6 (informational), + 4 (warning).
    first, second = destination.messages
    assert first.startswith(f"<110>1 {done.occurred_at.isoformat()} {WIKI} wiki - security-event - {{")
    assert second.startswith(f"<108>1 {failed.occurred_at.isoformat()} {WIKI} wiki - security-event - {{")
    assert all(message.isascii() and "\n" not in message for message in destination.messages)


def test_a_message_holds_every_column_of_the_event_and_nothing_else():
    columns = {column.name for column in SecurityEvent.__table__.columns}
    event = SecurityEvent(
        id=7, occurred_at=datetime(2026, 12, 18, tzinfo=UTC),
        event_type=EventType.hub_archived, by_operator=False, outcome=Outcome.success, details={},
    )

    assert set(_text_of(sending.message_of(event, WIKI).decode())) == columns


async def test_more_events_than_one_connection_carries_are_sent_over_several_in_order(
    sessions, authority, tmp_path, monkeypatch
):
    monkeypatch.setattr(sending, "BATCH", 2)
    for _ in range(5):
        await _record(sessions)
    worker = sessions_as(sessions, "worker")

    async with FakeLogDestination(authority, tmp_path / "destination") as destination:
        to = _destination(folder_of(tmp_path / "wiki", authority), destination.port)
        sent = [await send_waiting(worker, to.send, WIKI) for _ in range(4)]

    assert sent == [2, 2, 1, 0]
    assert destination.connections == 3
    assert [_text_of(m)["id"] for m in destination.messages] == [event.id for event in await _events(sessions)]


async def test_while_the_destination_is_out_of_reach_the_events_wait_and_then_all_arrive_in_order(
    sessions, authority, tmp_path, caplog
):
    for _ in range(3):
        await _record(sessions)
    port = _closed_port()
    destination = FakeLogDestination(authority, tmp_path / "destination", port=port)
    to = _destination(folder_of(tmp_path / "wiki", authority), port)
    waited: list[tuple[float, list[int]]] = []

    class Stop(Exception):
        pass

    async def sleep(seconds: float) -> None:
        waited.append((seconds, await _waiting(sessions)))
        if len(waited) == 1:
            # The destination is back; an event recorded meanwhile follows the others.
            await _record(sessions)
            await destination.__aenter__()
        else:
            raise Stop

    caplog.set_level(logging.INFO, logger=sending.__name__)
    try:
        with pytest.raises(Stop):
            await keep_sending(sessions_as(sessions, "worker"), to, sleep)
    finally:
        await destination.__aexit__()

    events = await _events(sessions)
    # After the failure it waited the longer time with all three still waiting; after sending, the shorter, with none.
    assert waited == [(sending.RETRY_SECONDS, [event.id for event in events[:3]]), (sending.IDLE_SECONDS, [])]
    assert [_text_of(m)["id"] for m in destination.messages] == [event.id for event in events]
    failure, again = [record for record in caplog.records if record.name == sending.__name__]
    assert failure.levelno == logging.ERROR
    assert f"Log destination localhost:{port}: the security events were not sent" in failure.getMessage()
    assert again.getMessage() == f"Log destination localhost:{port}: security events are sent again"


async def test_a_destination_whose_certificate_is_of_another_authority_is_sent_nothing(sessions, authority, tmp_path):
    await _record(sessions)
    (waiting,) = await _waiting(sessions)

    async with FakeLogDestination(Authority("someone else's authority"), tmp_path / "destination") as destination:
        to = _destination(folder_of(tmp_path / "wiki", authority), destination.port)
        with pytest.raises(ssl.SSLCertVerificationError):
            await send_waiting(sessions_as(sessions, "worker"), to.send, WIKI)

    assert destination.messages == []
    assert await _waiting(sessions) == [waiting]


async def test_a_destination_whose_certificate_is_for_another_name_is_sent_nothing(sessions, authority, tmp_path):
    await _record(sessions)

    async with FakeLogDestination(authority, tmp_path / "destination", host="logs.example.test") as destination:
        to = _destination(folder_of(tmp_path / "wiki", authority), destination.port)
        with pytest.raises(ssl.SSLCertVerificationError):
            await send_waiting(sessions_as(sessions, "worker"), to.send, WIKI)

    assert destination.messages == []
    assert len(await _waiting(sessions)) == 1


async def test_a_destination_that_refuses_the_wikis_certificate_leaves_the_events_waiting(
    sessions, authority, tmp_path
):
    await _record(sessions)

    async with FakeLogDestination(authority, tmp_path / "destination") as destination:
        # The wiki trusts the destination, and shows a certificate the destination's authority did not issue.
        folder = folder_of(tmp_path / "wiki", authority, proving=Authority("someone else's authority"))
        with pytest.raises((ssl.SSLError, ConnectionError)):
            await send_waiting(sessions_as(sessions, "worker"), _destination(folder, destination.port).send, WIKI)

    assert destination.messages == []
    assert len(await _waiting(sessions)) == 1


async def test_a_destination_that_does_not_speak_tls_is_sent_nothing(sessions, authority, tmp_path):
    await _record(sessions)
    received = bytearray()

    async def take(reader, writer):
        received.extend(await reader.read(65536))
        writer.close()

    server = await asyncio.start_server(take, "127.0.0.1", 0)
    try:
        to = _destination(folder_of(tmp_path / "wiki", authority), server.sockets[0].getsockname()[1])
        with pytest.raises((ssl.SSLError, ConnectionError)):
            await send_waiting(sessions_as(sessions, "worker"), to.send, WIKI)
    finally:
        server.close()
        await server.wait_closed()

    # Only the opening of TLS reached it: nothing of the event.
    assert b"security-event" not in received
    assert len(await _waiting(sessions)) == 1


async def test_two_workers_never_send_the_same_events(sessions):
    await _record(sessions)
    worker = sessions_as(sessions, "worker")
    sent_by_the_other: list[int] = []

    async def send(messages: list[bytes]) -> None:
        async def never(messages: list[bytes]) -> None:
            raise AssertionError("the second worker sent while the first was sending")

        sent_by_the_other.append(await send_waiting(worker, never, WIKI))

    assert await send_waiting(worker, send, WIKI) == 1
    assert sent_by_the_other == [0]
    assert await _waiting(sessions) == []


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT event_id FROM unsent_security_events",
        "DELETE FROM unsent_security_events",
        "UPDATE unsent_security_events SET event_id = 0",
        "TRUNCATE unsent_security_events",
    ],
)
async def test_the_api_adds_what_waits_and_neither_reads_nor_removes_it(sessions, statement):
    await _record(sessions)

    async with sessions_as(sessions, "api")() as session:
        with pytest.raises(DBAPIError) as refusal:
            await session.execute(text(statement))

    assert "permission denied" in str(refusal.value)
    assert len(await _waiting(sessions)) == 1


@pytest.mark.parametrize(
    "statement",
    ["UPDATE security_events SET outcome = 'success'", "DELETE FROM security_events", "TRUNCATE security_events"],
)
async def test_the_worker_reads_the_events_to_send_them_and_still_changes_none(sessions, statement):
    await _record(sessions)

    async with sessions_as(sessions, "worker")() as session:
        assert await session.scalar(select(func.count()).select_from(SecurityEvent)) == 1
        with pytest.raises(DBAPIError):
            await session.execute(text(statement))


def test_with_no_host_named_there_is_no_log_destination(tmp_path):
    assert log_destination(Settings(_env_file=None, log_destination_folder=tmp_path)) is None
    assert log_destination(Settings(_env_file=None, log_destination_host="  ", log_destination_folder=tmp_path)) is None


def test_the_log_destination_is_the_host_and_port_named_and_carries_the_wikis_name(authority, tmp_path):
    folder = folder_of(tmp_path, authority)

    named = log_destination(
        Settings(_env_file=None, log_destination_host="logs.example.test", log_destination_folder=folder)
    )
    other = log_destination(
        Settings(_env_file=None, log_destination_host="logs.example.test", log_destination_port=1514,
                 log_destination_folder=folder)
    )

    assert named == LogDestination(host="logs.example.test", port=6514, folder=folder, wiki=WIKI)
    assert other.port == 1514


@pytest.mark.parametrize("file", ["ca.crt", "client.crt", "client.key"])
@pytest.mark.parametrize("how", ["missing", "empty"])
def test_a_log_destination_named_without_one_of_its_files_is_refused_by_the_files_name(authority, tmp_path, file, how):
    folder = folder_of(tmp_path, authority)
    (folder / file).unlink()
    if how == "empty":
        (folder / file).touch()

    with pytest.raises(LogDestinationUnusable) as refused:
        log_destination(
            Settings(_env_file=None, log_destination_host="logs.example.test", log_destination_folder=folder)
        )

    assert str(folder / file) in str(refused.value)
    assert "WIKI_LOG_DESTINATION_HOST" in str(refused.value)


def test_the_worker_stops_at_start_naming_the_missing_file_of_a_log_destination(tmp_path):
    started = subprocess.run(
        [sys.executable, "-m", "course_work.worker"],
        cwd=ROOT,
        env={
            **os.environ,
            "WIKI_LOG_DESTINATION_HOST": "logs.example.test",
            "WIKI_LOG_DESTINATION_FOLDER": str(tmp_path),
        },
        capture_output=True,
        text=True,
    )

    assert started.returncode != 0
    assert str(tmp_path / "ca.crt") in started.stderr
    assert "LogDestinationUnusable" in started.stderr


async def test_the_events_recorded_before_wait_too_and_stay_when_the_migration_is_undone(empty_schema):
    def migrate(connection):
        config = Config("alembic.ini")
        config.attributes["connection"] = connection
        command.upgrade(config, "0070")
        run = connection.execute
        run(text("INSERT INTO security_events (event_type, outcome, details) VALUES ('hub_archived', 'success', '{}')"))
        run(text("INSERT INTO security_events (event_type, outcome, details) VALUES ('hub_created', 'success', '{}')"))
        command.upgrade(config, "head")
        events = run(text("SELECT id FROM security_events ORDER BY id")).scalars().all()
        waiting = run(text("SELECT event_id FROM unsent_security_events ORDER BY event_id")).scalars().all()
        command.downgrade(config, "0070")
        left = run(text("SELECT id FROM security_events ORDER BY id")).scalars().all()
        gone = run(text("SELECT to_regclass('unsent_security_events')")).scalar()
        return events, waiting, left, gone

    async with empty_schema.begin() as connection:
        events, waiting, left, gone = await connection.run_sync(migrate)

    assert len(events) == 2
    assert waiting == events == left
    assert gone is None
