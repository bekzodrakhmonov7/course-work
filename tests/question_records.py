import asyncio
import json
import uuid
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select

from course_work.config import get_settings
from course_work.models import QuestionRecord, User
from course_work.services.question_records import remove_past_their_time
from course_work.services.sessions import COOKIE_NAME
from tests.api import WikiClient
from tests.chat import sse_events

# A file the fake extractor reads as two passages: "%PDF-1.4" and "zebra stripes".
ZEBRA_PDF = b"%PDF-1.4\n|zebra stripes"


async def records(client: WikiClient) -> list[QuestionRecord]:
    async with client.sessions() as db:
        return list(await db.scalars(select(QuestionRecord).order_by(QuestionRecord.asked_at)))


REPORTED = {"input_tokens": 812, "output_tokens": 37, "total_tokens": 849}


async def ask_and_leave(
    client: WikiClient, token: str, session_id: str, question: str, at: str = "sentence", sent: list | None = None
) -> list[dict]:
    """Ask, and leave as soon as an event of the type `at` arrives (by default the first part of the answer), as the
    browser does when the asker stops it or closes the page. Each part of the body that arrives is added to `sent`.

    Goes to the application itself: the test client reads every answer to its end. Returns the events that came.
    """
    arrived = asyncio.Event()
    requests = [{"type": "http.request", "body": json.dumps({"content": question}).encode(), "more_body": False}]

    async def receive():
        if requests:
            return requests.pop()
        await arrived.wait()
        return {"type": "http.disconnect"}

    body = b""

    async def send(message):
        nonlocal body
        body += message.get("body", b"")
        if sent is not None and message.get("body"):
            sent.append(message["body"].decode())
        if f'"type": "{at}"'.encode() in body or f'"type":"{at}"'.encode() in body:
            arrived.set()

    path = f"/chat/sessions/{session_id}/messages"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"host", b"test"),
            (b"cookie", f"{COOKIE_NAME}={token}".encode()),
            (b"origin", get_settings().public_url.encode()),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("test", 80),
    }
    await client.app(scope, receive, send)
    return sse_events(body.decode())


async def seed(client: WikiClient, hub_id: str, asked_at: list[datetime], end: str = "answered") -> None:
    """Records of `hub_id` asked at the given times, made directly: many questions over HTTP meet the rate limit."""
    async with client.sessions() as db:
        asker = await db.scalar(select(User.id).where(User.email == "asker@example.com"))
        for at in asked_at:
            db.add(
                QuestionRecord(
                    asker_id=asker,
                    hub_id=UUID(hub_id),
                    session_id=uuid.uuid4(),
                    question=f"Seeded at {at.isoformat()}",
                    found=[],
                    answer="Seeded.",
                    end=end,
                    reason="unrelated" if end == "not_found" else None,
                    asked_at=at,
                    total_ms=1,
                    kept_until=at + timedelta(days=365),
                )
            )
        await db.commit()


def ask_in_the_past(client: WikiClient) -> None:
    """Move the wiki's clock years back: the database removes a record only once its time has passed by its own clock
    (ADR-0018), so a test that sees one removed asks it long ago."""
    client.clock.pass_(days=-3 * 365)


async def run_the_removal(client: WikiClient) -> None:
    """What the worker does every hour of its own accord, at the test's clock."""
    async with client.sessions() as session:
        await remove_past_their_time(session, client.clock())


async def record_count(client: WikiClient) -> int:
    async with client.sessions() as db:
        return await db.scalar(select(func.count()).select_from(QuestionRecord))


PERIOD = "/admin/question-records-period"
