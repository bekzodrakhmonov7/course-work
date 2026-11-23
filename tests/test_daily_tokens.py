"""A person uses at most `user_daily_tokens` and a hub at most `hub_daily_tokens` a UTC day, summed from the tokens in
and out of the question records (SR-12, spec "Limits that say why and until when", story 40).

Both are checked after the length and the rate, before anything is searched: a refused question makes no record, asks
no model and is one `limit_refused` security event. The time to ask again is the next UTC midnight.
"""

from datetime import UTC, datetime

from sqlalchemy import func, select

from course_work.config import get_settings
from course_work.models import QuestionRecord
from tests.api import WikiClient, add_first_system_administrator, add_user, auth_header, from_elsewhere, login, time_passes
from tests.hubs import add_member
from tests.test_chat import add_indexed_page, ask, sse_events, start_session

QUESTION = "handbook text"


async def _asker(client: WikiClient) -> tuple[str, str, str]:
    """A system administrator with an indexed hub and a session in it: their token, the hub and the session."""
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    return token, hub_id, await start_session(client, token, hub_id)


def _reports(client: WikiClient, tokens_in: int, tokens_out: int) -> None:
    client.providers.local.answering.usage = {
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "total_tokens": tokens_in + tokens_out,
    }


async def _record_count(client: WikiClient) -> int:
    async with client.sessions() as db:
        return await db.scalar(select(func.count()).select_from(QuestionRecord))


async def _limit_events(client: WikiClient, token: str) -> list[dict]:
    async with from_elsewhere(client) as reader:
        read = await reader.get("/admin/security-events", params={"type": "limit_refused"}, headers=auth_header(token))
    assert read.status_code == 200, read.text
    return read.json()["events"]


async def test_a_person_past_200000_tokens_today_is_refused_until_the_next_utc_midnight_and_answered_then(client):
    token, _, session_id = await _asker(client)
    _reports(client, 150_000, 49_999)
    assert (await ask(client, token, session_id, QUESTION)).status_code == 200
    # 199,999 of 200,000: one more question may still be asked, and it passes the quota.
    _reports(client, 1_000, 1_000)
    assert (await ask(client, token, session_id, QUESTION)).status_code == 200

    refused = await ask(client, token, session_id, QUESTION)

    assert refused.status_code == 429
    assert refused.json() == {
        "detail": "You have used today's allowance of the assistant. You can ask again at 00:00 UTC tomorrow.",
        "code": "user_daily_tokens",
        "retry_at": "2026-11-18T00:00:00Z",
    }
    # From 09:30 to midnight.
    assert refused.headers["Retry-After"] == str(14 * 3600 + 30 * 60)

    await time_passes(client, to=datetime(2026, 11, 18, 0, 0, tzinfo=UTC))
    answered = await ask(client, token, session_id, QUESTION)
    assert answered.status_code == 200
    assert [e["type"] for e in sse_events(answered.text)][-1] == "done"


async def test_a_question_past_the_quota_makes_no_record_asks_no_model_and_is_one_event(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "user_daily_tokens", 100)
    token, _, session_id = await _asker(client)
    _reports(client, 80, 20)
    await ask(client, token, session_id, QUESTION)
    records, asked = await _record_count(client), list(client.providers.local.answering.received)

    await ask(client, token, session_id, QUESTION)

    assert await _record_count(client) == records
    assert client.providers.local.answering.received == asked
    [event] = await _limit_events(client, token)
    assert (event["outcome"], event["details"], event["actor"]["name"], event["hub"]["name"]) == (
        "refused",
        {"limit": "user_daily_tokens"},
        "asker",
        "Handbook hub",
    )


async def test_a_hub_past_its_budget_refuses_every_member_and_other_hubs_still_answer(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "hub_daily_tokens", 100)
    token, hub_id, session_id = await _asker(client)
    other_hub, _ = await add_indexed_page(client, token, "Second", "handbook text")
    other_session = await start_session(client, token, other_hub)
    colleague = await add_user(client, "colleague@example.com")
    await add_member(client, token, hub_id, colleague["id"], "viewer")
    colleague_token = await login(client, "colleague@example.com")
    colleague_session = await start_session(client, colleague_token, hub_id)
    _reports(client, 60, 40)
    await ask(client, token, session_id, QUESTION)
    records = await _record_count(client)

    refused = await ask(client, colleague_token, colleague_session, QUESTION)

    assert refused.status_code == 429
    assert refused.json() == {
        "detail": "This hub has used today's allowance of the assistant. You can ask again at 00:00 UTC tomorrow.",
        "code": "hub_daily_tokens",
        "retry_at": "2026-11-18T00:00:00Z",
    }
    assert (await ask(client, token, session_id, QUESTION)).json()["code"] == "hub_daily_tokens"
    assert await _record_count(client) == records
    assert (await ask(client, token, other_session, QUESTION)).status_code == 200
    events = await _limit_events(client, token)
    assert sorted((e["actor"]["name"], e["details"]["limit"], e["hub"]["id"]) for e in events) == [
        ("asker", "hub_daily_tokens", hub_id),
        ("colleague", "hub_daily_tokens", hub_id),
    ]


async def test_the_quota_and_the_budget_are_read_from_the_installation_settings(client, monkeypatch):
    settings = get_settings()
    assert (settings.user_daily_tokens, settings.hub_daily_tokens) == (200_000, 2_000_000)
    monkeypatch.setattr(settings, "user_daily_tokens", 10)
    token, _, session_id = await _asker(client)
    _reports(client, 5, 4)

    statuses = [(await ask(client, token, session_id, QUESTION)).status_code for _ in range(3)]

    assert statuses == [200, 200, 429]


async def test_the_usage_screen_shows_todays_use_against_the_quota_and_the_budget(client):
    token, hub_id, session_id = await _asker(client)
    _reports(client, 300, 200)
    await ask(client, token, session_id, QUESTION)
    await time_passes(client, days=1)
    _reports(client, 30, 20)
    await ask(client, token, session_id, QUESTION)

    read = await client.get("/admin/usage", headers=auth_header(token))

    assert read.status_code == 200, read.text
    today = read.json()["today"]
    assert (today["user_daily_tokens"], today["hub_daily_tokens"]) == (200_000, 2_000_000)
    assert today["resets_at"] == "2026-11-19T00:00:00Z"
    assert {h["id"]: h["tokens"] for h in today["hubs"]}[hub_id] == 50
    assert [(p["name"], p["email"], p["tokens"]) for p in today["people"]] == [("asker", "asker@example.com", 50)]
