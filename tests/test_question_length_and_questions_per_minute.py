"""A question is at most `question_max_chars` long, and a person asks at most `questions_per_minute` a minute, across
hubs (SR-12, spec "Limits that say why and until when").

Both are checked before anything is searched: a refused question makes no record, asks no model and is one
`limit_refused` security event.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import limits.storage.memory
from sqlalchemy import func, select

from course_work.config import get_settings
from course_work.models import QuestionRecord
from tests.api import WikiClient, add_first_system_administrator, add_user, auth_header, from_elsewhere, login
from tests.hubs import add_member
from tests.test_chat import add_indexed_page, ask, sse_events, start_session


async def _asker(client: WikiClient) -> tuple[str, str]:
    """A system administrator with an indexed hub and a session in it: their token and the session."""
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    return token, await start_session(client, token, hub_id)


async def _record_count(client: WikiClient) -> int:
    async with client.sessions() as db:
        return await db.scalar(select(func.count()).select_from(QuestionRecord))


async def _limit_events(client: WikiClient, token: str) -> list[dict]:
    """The limit_refused events, read by the system administrator of `token` from an address of its own."""
    async with from_elsewhere(client) as reader:
        read = await reader.get("/admin/security-events", params={"type": "limit_refused"}, headers=auth_header(token))
    assert read.status_code == 200, read.text
    return read.json()["events"]


async def test_a_question_of_2001_characters_is_refused_with_its_length_and_one_of_2000_is_answered(client):
    token, session_id = await _asker(client)

    refused = await ask(client, token, session_id, "x" * 2001)
    answered = await ask(client, token, session_id, "x" * 2000)

    assert refused.status_code == 422
    assert refused.json() == {
        "detail": "A question can be at most 2,000 characters long. This one is 2,001.",
        "code": "question_length",
        "retry_at": None,
        "longest": 2000,
        "length": 2001,
    }
    assert answered.status_code == 200
    assert [e["type"] for e in sse_events(answered.text)][-1] == "done"


async def test_a_question_too_long_makes_no_record_asks_no_model_and_is_one_event_with_its_length_not_its_text(client):
    token, session_id = await _asker(client)
    asked_before = list(client.providers.local.received)

    await ask(client, token, session_id, "secret " * 300)

    assert await _record_count(client) == 0
    assert client.providers.local.received == asked_before
    [event] = await _limit_events(client, token)
    assert (event["outcome"], event["details"]) == ("refused", {"limit": "question_length", "length": 2100})
    assert event["actor"]["name"] == "asker"
    assert "secret" not in str(event)


async def test_the_longest_question_is_read_from_the_installation_settings(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "question_max_chars", 10)
    token, session_id = await _asker(client)

    refused = await ask(client, token, session_id, "x" * 11)

    assert refused.status_code == 422
    assert refused.json()["detail"] == "A question can be at most 10 characters long. This one is 11."
    assert (await ask(client, token, session_id, "x" * 10)).status_code == 200


async def test_the_question_box_reads_the_longest_question_from_the_installation_settings(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "question_max_chars", 10)
    token, _ = await _asker(client)

    limits_read = await client.get("/chat/limits", headers=auth_header(token))

    assert limits_read.status_code == 200
    assert limits_read.json() == {"question_max_chars": 10}
    assert (await client.get("/chat/limits")).status_code == 401


def _a_minute_passes(monkeypatch) -> None:
    """Move the limiter's clock, the real one it keeps its windows by, a minute and a second on."""
    real = limits.storage.memory.time.time
    monkeypatch.setattr(limits.storage.memory, "time", SimpleNamespace(time=lambda: real() + 61))


async def test_the_21st_question_within_a_minute_is_refused_until_when_and_after_the_minute_one_is_answered(
    client, monkeypatch
):
    token, session_id = await _asker(client)
    for _ in range(20):
        assert (await ask(client, token, session_id, "What does the handbook say?")).status_code == 200
    before = datetime.now(UTC)

    refused = await ask(client, token, session_id, "One more?")

    assert refused.status_code == 429
    body = refused.json()
    assert body["code"] == "question_rate"
    retry_at = datetime.fromisoformat(body["retry_at"])
    assert retry_at.utcoffset() == timedelta(0)
    assert before - timedelta(seconds=60) < retry_at <= before + timedelta(seconds=61)
    assert body["detail"] == f"You have asked 20 questions in the last minute. You can ask again at {retry_at:%H:%M} UTC."
    assert 1 <= int(refused.headers["Retry-After"]) <= 61

    _a_minute_passes(monkeypatch)
    assert (await ask(client, token, session_id, "And now?")).status_code == 200


async def test_the_rate_counts_the_questions_of_the_last_60_seconds_and_retry_at_is_a_minute_after_the_oldest(
    client, monkeypatch
):
    """Not a window fixed at the first question: half the questions a minute ago and half 30 s later leave only the
    first half's room free a minute after the first."""
    start = datetime.now(UTC).timestamp()
    limiter_now = [start]
    monkeypatch.setattr(limits.storage.memory, "time", SimpleNamespace(time=lambda: limiter_now[0]))
    token, session_id = await _asker(client)
    for _ in range(10):
        assert (await ask(client, token, session_id, "Q?")).status_code == 200
    limiter_now[0] = start + 30
    for _ in range(10):
        assert (await ask(client, token, session_id, "Q?")).status_code == 200

    limiter_now[0] = start + 61
    statuses = [(await ask(client, token, session_id, "Q?")).status_code for _ in range(11)]

    assert statuses == [200] * 10 + [429]
    refused = await ask(client, token, session_id, "Q?")
    # A minute after the oldest question still counted, the first of those asked 30 s in.
    retry_at = datetime.fromisoformat(refused.json()["retry_at"])
    assert abs(retry_at - datetime.fromtimestamp(start + 90, UTC)) < timedelta(seconds=1)
    assert refused.json()["questions"] == 20


async def test_a_question_past_the_rate_makes_no_record_asks_no_model_and_is_one_event(client):
    token, session_id = await _asker(client)
    for _ in range(20):
        await ask(client, token, session_id, "What does the handbook say?")
    records, asked = await _record_count(client), list(client.providers.local.received)

    await ask(client, token, session_id, "One more?")

    assert await _record_count(client) == records
    assert client.providers.local.received == asked
    [event] = await _limit_events(client, token)
    assert (event["outcome"], event["details"], event["actor"]["name"]) == ("refused", {"limit": "question_rate"}, "asker")


async def test_the_rate_is_per_person_so_two_people_behind_one_address_each_get_their_20_across_hubs(client):
    token, session_id = await _asker(client)
    hub_id, _ = await add_indexed_page(client, token, "Second", "second text")
    other_session = await start_session(client, token, hub_id)
    colleague_user = await add_user(client, "colleague@example.com")
    await add_member(client, token, hub_id, colleague_user["id"], "viewer")
    colleague = await login(client, "colleague@example.com")
    colleague_session = await start_session(client, colleague, hub_id)

    for i in range(20):
        assert (await ask(client, token, session_id if i % 2 else other_session, "Q?")).status_code == 200
    assert (await ask(client, token, other_session, "Q?")).status_code == 429

    for _ in range(20):
        assert (await ask(client, colleague, colleague_session, "Q?")).status_code == 200


async def test_the_questions_per_minute_are_read_from_the_installation_settings(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "questions_per_minute", 2)
    token, session_id = await _asker(client)

    statuses = [(await ask(client, token, session_id, "Q?")).status_code for _ in range(3)]

    assert statuses == [200, 200, 429]
