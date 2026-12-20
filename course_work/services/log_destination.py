"""The log destination: where the worker sends every security event (V16.4.3, GLOSSARY "Log destination",
docs/adr/0032).

The destination is the organisation's own log system, on another machine: an application that is broken into cannot
rewrite what has already arrived there. Each event is one syslog message (RFC 5424) whose text is the event as its
table keeps it, as JSON, sent over TLS with octet counting (RFC 5425). The destination's certificate and name are
checked against the authority in the folder of the destination's files, and the wiki proves itself with its client
certificate.

An event waits as a row of `unsent_security_events`, written with it. `send_waiting` sends the oldest that wait, in
the order of their numbers, and removes their rows only once the destination has taken them without refusing and the
connection was closed in order; anything else leaves them waiting, and they are sent again. So an event may arrive
twice: its number, the `id` of its text, tells a second arrival from a first. Syslog has no answer that says a message
was stored, so what a destination loses after taking it the wiki cannot know. An event whose transaction was committed
after one of a later number was sent arrives after it.

`keep_sending` does that for ever, as the worker's third job. A failure is a line of the worker's log and nothing
more: no page of the wiki waits for the destination.
"""

import asyncio
import json
import logging
import ssl
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.config import Settings
from course_work.models import SecurityEvent, SecurityEventOutcome, UnsentSecurityEvent

logger = logging.getLogger(__name__)

# How many events one connection carries.
BATCH = 100
# How long the worker waits before looking again when nothing waited, and after a failure.
IDLE_SECONDS = 5
RETRY_SECONDS = 30
# How long connecting, sending and closing may each take.
TIMEOUT_SECONDS = 10
# How long the wiki listens, once it has sent, for a destination that refuses it.
REFUSAL_SECONDS = 1

# The files of the destination's folder: the authority, and the wiki's client certificate and its key.
AUTHORITY, CERTIFICATE, KEY = "ca.crt", "client.crt", "client.key"

# Syslog's facility 13 (log audit); severity 6 (informational) for an act done, 4 (warning) for one refused or failed.
_FACILITY = 13
_SEVERITY = {SecurityEventOutcome.success: 6}
_OTHER_SEVERITY = 4
# One worker sends at a time (a transaction-level advisory lock), so that two never send the same events.
_ONE_SENDER = 7_016_004_003

Send = Callable[[list[bytes]], Awaitable[None]]


class LogDestinationUnusable(RuntimeError):
    """A log destination is named, and a file it needs is missing or empty."""


@dataclass(frozen=True)
class LogDestination:
    """The log destination of the installation, and the name the wiki's messages carry as their host."""

    host: str
    port: int
    folder: Path
    wiki: str

    def _context(self) -> ssl.SSLContext:
        # The destination's certificate must be of this authority and for `host`; TLS 1.2 or later.
        context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=self.folder / AUTHORITY)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.folder / CERTIFICATE, self.folder / KEY)
        return context

    async def send(self, messages: list[bytes]) -> None:
        """Send the messages over one connection and close it in order. Raises when the destination is out of reach,
        its certificate is not the authority's or not for its name, it refuses the wiki's certificate, or the
        connection ends otherwise than by both sides closing it: the messages then count as not sent."""
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(
                self.host,
                self.port,
                ssl=self._context(),
                ssl_handshake_timeout=TIMEOUT_SECONDS,
                ssl_shutdown_timeout=TIMEOUT_SECONDS,
            ),
            TIMEOUT_SECONDS,
        )
        try:
            # Octet counting: each message after its length in bytes and a space.
            writer.write(b"".join(b"%d %b" % (len(message), message) for message in messages))
            await asyncio.wait_for(writer.drain(), TIMEOUT_SECONDS)
            # Syslog answers nothing, and under TLS 1.3 a destination refuses the wiki's certificate only after the
            # wiki has begun to send. So the wiki listens a moment: silence is the answer of a destination that took
            # the messages; an alert or the end of the connection is a refusal.
            try:
                await asyncio.wait_for(reader.read(1), REFUSAL_SECONDS)
            except TimeoutError:
                pass
            else:
                raise ConnectionError("the log destination ended the connection before the wiki had closed it")
        finally:
            writer.close()
            await asyncio.wait_for(writer.wait_closed(), TIMEOUT_SECONDS)


def log_destination(settings: Settings) -> LogDestination | None:
    """The log destination the settings name, or None when they name none.

    Raises `LogDestinationUnusable`, naming the file, when one is named and a file of its folder is missing or empty.
    """
    host = settings.log_destination_host.strip()
    if not host:
        return None
    folder = settings.log_destination_folder
    for name in (AUTHORITY, CERTIFICATE, KEY):
        file = folder / name
        try:
            empty = file.stat().st_size == 0
        except OSError:
            empty = True
        if empty:
            raise LogDestinationUnusable(
                f"WIKI_LOG_DESTINATION_HOST names the log destination {host}, but {file} is missing or empty: "
                f"the folder needs {AUTHORITY}, {CERTIFICATE} and {KEY} (README, \"Sending the logs away\")."
            )
    wiki = urlsplit(settings.public_url).hostname or "wiki"
    return LogDestination(host=host, port=settings.log_destination_port, folder=folder, wiki=wiki)


def message_of(event: SecurityEvent, wiki: str) -> bytes:
    """The syslog message (RFC 5424) of an event: the event as its table keeps it, as JSON, and nothing more."""
    priority = _FACILITY * 8 + _SEVERITY.get(event.outcome, _OTHER_SEVERITY)
    text = json.dumps(
        {
            "id": event.id,
            "occurred_at": event.occurred_at.isoformat(),
            "event_type": event.event_type.value,
            "actor_id": event.actor_id and str(event.actor_id),
            "actor_email": event.actor_email,
            "by_operator": event.by_operator,
            "object_type": event.object_type and event.object_type.value,
            "object_id": event.object_id,
            "hub_id": event.hub_id and str(event.hub_id),
            "outcome": event.outcome.value,
            "source_address": event.source_address,
            "details": event.details,
        }
    )
    # Version 1, the event's own time, the wiki's name, the application, no process, the kind of message, no
    # structured data. The JSON is ASCII: what is not is escaped.
    return f"<{priority}>1 {event.occurred_at.isoformat()} {wiki} wiki - security-event - {text}".encode("ascii")


async def send_waiting(sessions: async_sessionmaker[AsyncSession], send: Send, wiki: str) -> int:
    """Send the oldest events that wait, at most `BATCH`, and remove their rows; how many were sent. Whatever `send`
    raises is raised, and the events wait on."""
    async with sessions() as session:
        if not await session.scalar(select(func.pg_try_advisory_xact_lock(_ONE_SENDER))):
            # Another worker is sending.
            return 0
        events = (
            await session.scalars(
                select(SecurityEvent)
                .join(UnsentSecurityEvent, UnsentSecurityEvent.event_id == SecurityEvent.id)
                .order_by(SecurityEvent.id)
                .limit(BATCH)
            )
        ).all()
        if not events:
            return 0
        await send([message_of(event, wiki) for event in events])
        await session.execute(
            delete(UnsentSecurityEvent).where(UnsentSecurityEvent.event_id.in_([event.id for event in events]))
        )
        await session.commit()
        return len(events)


async def keep_sending(
    sessions: async_sessionmaker[AsyncSession],
    destination: LogDestination,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Send the events that wait to the log destination, for ever: the worker's third job. A failure is logged, the
    events wait, and they are sent again after `RETRY_SECONDS`."""
    failing = False
    while True:
        try:
            sent = await send_waiting(sessions, destination.send, destination.wiki)
        except Exception as error:
            # The destination or the database is out of reach, or the destination refused: nothing is lost.
            failing = True
            logger.error(
                "Log destination %s:%s: the security events were not sent (%s: %s); they wait and are sent again in "
                "%s seconds",
                destination.host,
                destination.port,
                type(error).__name__,
                error,
                RETRY_SECONDS,
            )
            await sleep(RETRY_SECONDS)
            continue
        if failing and sent:
            failing = False
            logger.info("Log destination %s:%s: security events are sent again", destination.host, destination.port)
        if sent < BATCH:
            await sleep(IDLE_SECONDS)
