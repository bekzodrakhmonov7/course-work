"""The answering model receives the system prompt with the passages, the last few exchanges of the chat session and
the question asked now, never the whole session (spec grounded-answer, "The exchanges sent").

An exchange is a question together with the answer stored after it, a "not found" sentence included.
"""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from course_work.config import Settings, get_settings
from course_work.services.rag.ai_retrieval import datamarked
from tests.answers import NOT_FOUND_SENTENCE, ask_writing, below_the_relevance_limit, handbook
from tests.api import WikiClient, auth_header


def sent(messages) -> list[tuple[str, str]]:
    """What the model was given after the system prompt, as (who, text); earlier exchanges come datamarked."""
    return [(type(m).__name__, m.content) for m in messages[1:]]


async def test_after_four_exchanges_the_model_receives_the_last_three_and_the_question_asked_now(client: WikiClient):
    token, _, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "Q1", ["Aa [1]."])
    await ask_writing(client, token, session_id, "What about holidays?", ["Nothing of holidays."])
    await ask_writing(client, token, session_id, "Q3", ["Ac [1]."])
    await ask_writing(client, token, session_id, "Q4", ["Ad [1]."])

    _, [messages] = await ask_writing(client, token, session_id, "Q5", ["Ae [1]."])

    assert type(messages[0]).__name__ == "SystemMessage"
    assert sent(messages) == [
        ("HumanMessage", datamarked("What about holidays?")),
        ("AIMessage", datamarked(NOT_FOUND_SENTENCE)),
        ("HumanMessage", "Q3"),
        ("AIMessage", "Ac."),
        ("HumanMessage", "Q4"),
        ("AIMessage", "Ad."),
        ("HumanMessage", "Q5"),
    ]


async def test_a_question_with_no_answer_stored_after_it_is_never_sent_again(client: WikiClient):
    token, _, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "Q1", ["Aa [1]."])

    async def fail(messages):
        raise ConnectionError("the answering model is unavailable")
        yield

    client.providers.local.answering = SimpleNamespace(astream=fail)
    resp = await client.post(f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "Q2"})
    assert "error" in resp.text

    _, [messages] = await ask_writing(client, token, session_id, "Q3", ["Ac [1]."])

    assert sent(messages) == [("HumanMessage", "Q1"), ("AIMessage", "Aa."), ("HumanMessage", "Q3")]


@pytest.mark.parametrize(
    ("exchanges", "expected"),
    [
        (0, [("HumanMessage", "Q3")]),
        (1, [("HumanMessage", "Q2"), ("AIMessage", "Ab."), ("HumanMessage", "Q3")]),
    ],
)
async def test_the_number_of_exchanges_sent_is_a_setting(client: WikiClient, monkeypatch, exchanges, expected):
    monkeypatch.setattr(get_settings(), "chat_exchanges_sent", exchanges)
    token, _, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "Q1", ["Aa [1]."])
    await ask_writing(client, token, session_id, "Q2", ["Ab [1]."])

    _, [messages] = await ask_writing(client, token, session_id, "Q3", ["Ac [1]."])

    assert sent(messages) == expected


def test_three_exchanges_are_sent_when_the_setting_is_unset():
    assert Settings(_env_file=None).chat_exchanges_sent == 3


@pytest.mark.parametrize("value", ["-1", "1.5", "three", ""])
def test_the_wiki_refuses_to_start_when_the_setting_is_not_a_whole_number_of_zero_or_more(monkeypatch, value):
    monkeypatch.setenv("WIKI_CHAT_EXCHANGES_SENT", value)

    with pytest.raises(ValidationError, match="chat_exchanges_sent"):
        Settings(_env_file=None)


async def test_the_relevance_limit_counts_every_message_of_the_session_not_the_exchanges_sent(
    client: WikiClient, monkeypatch
):
    monkeypatch.setattr(get_settings(), "chat_exchanges_sent", 0)
    token, _, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "handbook text", ["It is a handbook."])
    below_the_relevance_limit(client)

    _, given = await ask_writing(client, token, session_id, "What about holidays?", ["Nothing of holidays."])

    assert len(given) == 1  # not the session's first question, though nothing earlier is sent


async def test_the_search_receives_only_the_question_asked_now(client: WikiClient):
    token, _, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "Q1", ["Aa [1]."])
    embedding = client.providers.local.embedding
    embedding.received.clear()

    await ask_writing(client, token, session_id, "Q2", ["Ab [1]."])

    assert embedding.received == ["Q2"]
