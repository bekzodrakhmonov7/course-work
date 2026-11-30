"""A question the hub does not answer ends "not found": the asker sees one fixed sentence naming the hub, and the
question record keeps the reason (GLOSSARY "Not found").

The answering model is fake: it writes the chunks each test gives it, as a model following the prompt would.
"""

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from course_work.models import QuestionRecord
from course_work.services.rag.ai_retrieval import datamarked
from tests.api import WikiClient, add_first_system_administrator, auth_header, login
from tests.hubs import create_hub
from tests.test_chat import add_indexed_page, sse_events, start_session

SENTENCE = 'I couldn\'t find an answer to this in the "Handbook hub" hub.'


async def ask(client: WikiClient, token: str, session_id: str, question: str, chunks: list[str]):
    """Ask with an answering model, the hub's default, that writes `chunks`; return the events and what the model was
    given."""
    given = []

    async def write(messages):
        given.append(messages)
        for chunk in chunks:
            yield SimpleNamespace(content=chunk)

    client.providers.local.answering = SimpleNamespace(astream=write)
    resp = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": question}
    )
    assert resp.status_code == 200, resp.text
    return sse_events(resp.text), given


async def handbook(client: WikiClient) -> tuple[str, str, str]:
    """A hub "Handbook" with one indexed page, and a chat session in it; returns (token, hub id, session id)."""
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    return token, hub_id, await start_session(client, token, hub_id)


async def records(client: WikiClient) -> list[QuestionRecord]:
    async with client.sessions() as db:
        return list(await db.scalars(select(QuestionRecord).order_by(QuestionRecord.asked_at)))


async def stored(client: WikiClient, token: str, session_id: str) -> list[tuple[str, str, list | None]]:
    session = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()
    return [(m["role"], m["content"], m["sources"]) for m in session["messages"]]


async def test_a_model_that_writes_nothing_ends_not_found_unanswered(client: WikiClient):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "handbook", [])

    assert [(e["type"], e.get("content"), e.get("grounded")) for e in events] == [
        ("not_found", SENTENCE, None),
        ("done", None, None),
    ]
    assert (await stored(client, token, session_id))[1] == ("assistant", SENTENCE, [])
    [record] = await records(client)
    assert (record.end, record.reason, record.model) == ("not_found", "unanswered", "local-answering")


async def test_an_answer_saying_in_its_own_words_that_the_documentation_does_not_tell_ends_not_found_unanswered(
    client: WikiClient,
):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "Holidays?", ["The sentences do not tell ", "about holidays."])

    assert [e["type"] for e in events] == ["not_found", "done"]
    [record] = await records(client)
    assert (record.end, record.reason, record.answer) == ("not_found", "unanswered", SENTENCE)


async def test_a_hub_with_no_passage_ends_the_question_not_found_unrelated_without_calling_the_model(
    client: WikiClient,
):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub = await create_hub(client, token, "Empty")
    session_id = await start_session(client, token, hub["id"])

    resp = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "Anything?"}
    )

    sentence = 'I couldn\'t find an answer to this in the "Empty" hub.'
    assert [(e["type"], e["content"]) for e in sse_events(resp.text)] == [("not_found", sentence), ("done", None)]
    assert client.providers.local.answering.received == []  # no model is asked in a hub with no passage
    assert (await stored(client, token, session_id))[1] == ("assistant", sentence, [])
    [record] = await records(client)
    assert (record.end, record.reason, record.model, record.found) == ("not_found", "unrelated", None, [])


async def test_the_prompt_keeps_the_model_to_the_sentences_and_the_session_and_teaches_no_mark(client: WikiClient):
    token, _, session_id = await handbook(client)

    _, [messages] = await ask(client, token, session_id, "handbook", ["Answer [1]."])

    prompt = messages[0].content
    assert "Answer only from the sentences in the context and from your own earlier answers" in prompt
    assert "no examples and no calculations" in prompt
    assert "at most three" in prompt and "Copy each number exactly as it is given." in prompt
    assert "NOT FOUND" not in prompt


async def test_a_later_request_about_an_earlier_answer_goes_to_the_model_with_the_session_and_is_answered(
    client: WikiClient,
):
    token, _, session_id = await handbook(client)
    await ask(client, token, session_id, "What about holidays?", ["Nothing of holidays."])
    await ask(client, token, session_id, "What does the handbook say?", ["It says a lot [1]. Of holidays nothing."])

    events, [messages] = await ask(client, token, session_id, "Make it shorter", ["A lot [1]."])

    assert [(type(m).__name__, m.content) for m in messages[1:]] == [
        ("HumanMessage", datamarked("What about holidays?")),
        ("AIMessage", datamarked(SENTENCE)),
        ("HumanMessage", datamarked("What does the handbook say?")),
        ("AIMessage", datamarked("It says a lot.")),
        ("HumanMessage", "Make it shorter"),
    ]
    assert [e["type"] for e in events] == ["sentence", "done"]
    assert [(r.end, r.reason) for r in await records(client)] == [
        ("not_found", "unanswered"),
        ("answered", None),  # answered in part
        ("answered", None),
    ]


# ---------- the relevance limit: "not found" before the model (docs/adr/0022) ----------
# The fake reranking model scores every sentence alike, 1.0 unless a test says otherwise; the relevance limit of the
# tests' reranking model is 0.5.

BELOW = 0.1


def below_the_relevance_limit(client: WikiClient):
    """As a reranking model that scores every sentence of the hub below the relevance limit."""
    client.providers.reranking.otherwise = BELOW


async def test_a_first_question_whose_best_sentence_scores_below_the_relevance_limit_ends_unrelated_without_the_model(
    client: WikiClient,
):
    below_the_relevance_limit(client)
    token, _, session_id = await handbook(client)

    events, given = await ask(client, token, session_id, "What about holidays?", ["Holidays are [1]."])

    assert given == []
    assert [(e["type"], e["content"]) for e in events] == [("not_found", SENTENCE), ("done", None)]
    assert (await stored(client, token, session_id))[1] == ("assistant", SENTENCE, [])
    [record] = await records(client)
    assert (record.end, record.reason, record.model, record.answer) == ("not_found", "unrelated", None, SENTENCE)
    assert (record.reranking_model, record.reranking_scores) == ("fake-reranking", [BELOW])


@pytest.mark.parametrize("score", [0.5, 0.9], ids=["at the limit", "above the limit"])
async def test_a_first_question_whose_best_sentence_reaches_the_relevance_limit_goes_to_the_model(
    client: WikiClient, score: float
):
    client.providers.reranking.otherwise = score
    token, _, session_id = await handbook(client)

    events, given = await ask(client, token, session_id, "What about holidays?", ["The handbook is text [1]."])

    assert len(given) == 1
    assert [e["type"] for e in events] == ["sentence", "done"]


async def test_only_the_best_sentence_counts_against_the_relevance_limit(client: WikiClient):
    below_the_relevance_limit(client)
    client.providers.reranking.table = {"Leave is 20 days.": 0.7}
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "The handbook is long. Leave is 20 days.")
    session_id = await start_session(client, token, hub_id)

    _, given = await ask(client, token, session_id, "How long is leave?", ["Leave is 20 days [1]."])

    assert len(given) == 1
    [record] = await records(client)
    assert (record.end, record.reranking_model, record.reranking_scores) == ("answered", "fake-reranking", [0.7, BELOW])


async def test_a_later_question_of_the_session_is_never_ended_by_the_relevance_limit(client: WikiClient):
    token, _, session_id = await handbook(client)
    await ask(client, token, session_id, "handbook text", ["It is a handbook [1]."])
    below_the_relevance_limit(client)

    events, given = await ask(client, token, session_id, "And how many days?", ["Handbook text [1]."])

    assert len(given) == 1
    assert [e["type"] for e in events] == ["sentence", "done"]
    assert [(r.end, r.reason, r.reranking_scores) for r in await records(client)] == [
        ("answered", None, [1.0]),
        ("answered", None, [BELOW]),
    ]


async def test_a_change_of_the_relevance_limit_holds_from_the_next_question_without_a_rebuild(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    _, given = await ask(client, token, session_id, "What about holidays?", ["Handbook text [1]."])
    assert len(given) == 1

    client.providers.set_relevance_limit(1.0)  # the worker does not run again: nothing is rebuilt
    client.providers.reranking.otherwise = 0.99
    _, given = await ask(client, token, await start_session(client, token, hub_id), "What about holidays?", ["..."])

    assert given == []
    assert [(r.end, r.reason) for r in await records(client)] == [("answered", None), ("not_found", "unrelated")]
