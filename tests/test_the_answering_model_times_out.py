"""An answering model that does not answer in time ends the question failed: it is given a wait for its first token
and a wait between tokens, both installation settings, with no cap on the whole answer (spec question-records-complete,
decision 7).

The waits are set to fractions of a second here; the model waits longer than them, or not, by sleeping.
"""

import asyncio
from types import SimpleNamespace

import pytest

from course_work.config import Settings, get_settings
from tests.api import WikiClient, add_first_system_administrator, auth_header, login
from tests.test_chat import add_indexed_page, sse_events, start_session
from tests.test_question_records import records

TIMED_OUT = "The AI model did not respond in time. Please try again."


def chunk(text: str):
    return type("Chunk", (), {"content": text})()


@pytest.fixture
def waits(monkeypatch):
    monkeypatch.setattr(get_settings(), "answer_first_token_wait_seconds", 0.3)
    monkeypatch.setattr(get_settings(), "answer_between_tokens_wait_seconds", 0.3)


async def ask_a_model_that(client: WikiClient, writes) -> list[dict]:
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    session_id = await start_session(client, token, hub_id)
    client.providers.local.answering = SimpleNamespace(astream=writes)
    resp = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "handbook text"}
    )
    return sse_events(resp.text)


async def test_a_model_silent_past_the_first_token_wait_ends_failed_and_the_asker_sees_the_timeout(
    client: WikiClient, waits
):
    async def silent(messages):
        await asyncio.sleep(5)
        yield chunk("Too late")

    events = await ask_a_model_that(client, silent)

    assert events == [{"type": "error", "content": TIMED_OUT}]
    [record] = await records(client)
    assert (record.end, record.answer) == ("failed", "")


async def test_a_model_that_stops_between_tokens_past_the_wait_ends_failed_with_the_answer_as_far_as_it_arrived(
    client: WikiClient, waits
):
    async def stops(messages):
        yield chunk("The hand")
        await asyncio.sleep(5)
        yield chunk("book")

    events = await ask_a_model_that(client, stops)

    assert [e["type"] for e in events] == ["token", "error"]
    assert events[-1]["content"] == TIMED_OUT
    [record] = await records(client)
    assert (record.end, record.answer) == ("failed", "The hand")


async def test_a_slow_model_that_never_exceeds_either_wait_answers_normally(client: WikiClient, waits):
    # Each token comes within the waits, the whole answer after longer than either.
    async def slow(messages):
        for text in ["The ", "hand", "book ", "[1]"]:
            await asyncio.sleep(0.15)
            yield chunk(text)

    events = await ask_a_model_that(client, slow)

    assert "".join(e["content"] for e in events if e["type"] == "token") == "The handbook [1]"
    assert events[-1]["type"] == "done"
    [record] = await records(client)
    assert record.end == "answered"


def test_the_model_waits_120_seconds_for_the_first_token_and_60_between_tokens_when_unset():
    settings = Settings(_env_file=None)
    assert (settings.answer_first_token_wait_seconds, settings.answer_between_tokens_wait_seconds) == (120, 60)


def test_both_waits_are_read_from_the_installation_settings(monkeypatch):
    monkeypatch.setenv("WIKI_ANSWER_FIRST_TOKEN_WAIT_SECONDS", "30")
    monkeypatch.setenv("WIKI_ANSWER_BETWEEN_TOKENS_WAIT_SECONDS", "10")
    settings = Settings(_env_file=None)
    assert (settings.answer_first_token_wait_seconds, settings.answer_between_tokens_wait_seconds) == (30, 10)
