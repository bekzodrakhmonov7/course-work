"""A question the hub does not answer ends "not found": the asker sees one fixed sentence naming the hub, and the
question record keeps the reason (GLOSSARY "Not found").

The answering model is fake: it writes the chunks each test gives it, as a model following the prompt would. The
question is asked of the module that answers it (`tests/answers.answered`), not over HTTP.
"""


import pytest

from course_work.services.rag.ai_retrieval import datamarked
from tests.answers import (
    BELOW,
    NOT_FOUND_SENTENCE,
    answered,
    answered_writing,
    below_the_relevance_limit,
    handbook,
    stored_messages,
    told,
)
from tests.api import WikiClient, add_first_system_administrator, login
from tests.chat import add_indexed_page, start_session
from tests.hubs import create_hub
from tests.question_records import records


async def test_a_model_that_writes_nothing_ends_not_found_unanswered(client: WikiClient):
    token, _, session_id = await handbook(client)

    events, _ = await answered_writing(client, session_id, "handbook", [])

    assert told(events) == [("not_found", NOT_FOUND_SENTENCE), ("done", None)]
    assert events[-1].grounded is None
    assert (await stored_messages(client, token, session_id))[1] == ("assistant", NOT_FOUND_SENTENCE, [])
    [record] = await records(client)
    assert (record.end, record.reason, record.model) == ("not_found", "unanswered", "local-answering")


async def test_an_answer_saying_in_its_own_words_that_the_documentation_does_not_tell_ends_not_found_unanswered(
    client: WikiClient,
):
    token, _, session_id = await handbook(client)

    events, _ = await answered_writing(client, session_id, "Holidays?", ["The sentences do not tell ", "about holidays."])

    assert [kind for kind, _ in told(events)] == ["not_found", "done"]
    [record] = await records(client)
    assert (record.end, record.reason, record.answer) == ("not_found", "unanswered", NOT_FOUND_SENTENCE)


async def test_a_hub_with_no_passage_ends_the_question_not_found_unrelated_without_calling_the_model(
    client: WikiClient,
):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub = await create_hub(client, token, "Empty")
    session_id = await start_session(client, token, hub["id"])

    events = await answered(client, session_id, "Anything?")

    sentence = 'I couldn\'t find an answer to this in the "Empty" hub.'
    assert told(events) == [("not_found", sentence), ("done", None)]
    assert client.providers.local.answering.received == []  # no model is asked in a hub with no passage
    assert (await stored_messages(client, token, session_id))[1] == ("assistant", sentence, [])
    [record] = await records(client)
    assert (record.end, record.reason, record.model, record.found) == ("not_found", "unrelated", None, [])


async def test_the_prompt_keeps_the_model_to_the_sentences_and_the_session_and_teaches_no_mark(client: WikiClient):
    token, _, session_id = await handbook(client)

    _, [messages] = await answered_writing(client, session_id, "handbook", ["Answer [1]."])

    prompt = messages[0].content
    assert "Answer only from the sentences in the context and from your own earlier answers" in prompt
    assert "no examples and no calculations" in prompt
    assert "at most three" in prompt and "Copy each number exactly as it is given." in prompt
    assert "NOT FOUND" not in prompt


async def test_a_later_request_about_an_earlier_answer_goes_to_the_model_with_the_session_and_is_answered(
    client: WikiClient,
):
    token, _, session_id = await handbook(client)
    await answered_writing(client, session_id, "What about holidays?", ["Nothing of holidays."])
    await answered_writing(client, session_id, "What does the handbook say?", ["It says a lot [1]. Of holidays nothing."])

    events, [messages] = await answered_writing(client, session_id, "Make it shorter", ["A lot [1]."])

    assert [(type(m).__name__, m.content) for m in messages[1:]] == [
        ("HumanMessage", datamarked("What about holidays?")),
        ("AIMessage", datamarked(NOT_FOUND_SENTENCE)),
        ("HumanMessage", datamarked("What does the handbook say?")),
        ("AIMessage", datamarked("It says a lot.")),
        ("HumanMessage", "Make it shorter"),
    ]
    assert [kind for kind, _ in told(events)] == ["sentence", "done"]
    assert [(r.end, r.reason) for r in await records(client)] == [
        ("not_found", "unanswered"),
        ("answered", None),  # answered in part
        ("answered", None),
    ]


# ---------- the relevance limit: "not found" before the model (docs/adr/0022) ----------
# The fake reranking model scores every sentence alike, 1.0 unless a test says otherwise; the relevance limit of the
# tests' reranking model is 0.5.


async def test_a_first_question_whose_best_sentence_scores_below_the_relevance_limit_ends_unrelated_without_the_model(
    client: WikiClient,
):
    below_the_relevance_limit(client)
    token, _, session_id = await handbook(client)

    events, given = await answered_writing(client, session_id, "What about holidays?", ["Holidays are [1]."])

    assert given == []
    assert told(events) == [("not_found", NOT_FOUND_SENTENCE), ("done", None)]
    assert (await stored_messages(client, token, session_id))[1] == ("assistant", NOT_FOUND_SENTENCE, [])
    [record] = await records(client)
    assert (record.end, record.reason, record.model, record.answer) == ("not_found", "unrelated", None, NOT_FOUND_SENTENCE)
    assert (record.reranking_model, record.reranking_scores) == ("fake-reranking", [BELOW])


@pytest.mark.parametrize("score", [0.5, 0.9], ids=["at the limit", "above the limit"])
async def test_a_first_question_whose_best_sentence_reaches_the_relevance_limit_goes_to_the_model(
    client: WikiClient, score: float
):
    client.providers.reranking.otherwise = score
    token, _, session_id = await handbook(client)

    events, given = await answered_writing(client, session_id, "What about holidays?", ["The handbook is text [1]."])

    assert len(given) == 1
    assert [kind for kind, _ in told(events)] == ["sentence", "done"]


async def test_only_the_best_sentence_counts_against_the_relevance_limit(client: WikiClient):
    below_the_relevance_limit(client)
    client.providers.reranking.table = {"Leave is 20 days.": 0.7}
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "The handbook is long. Leave is 20 days.")
    session_id = await start_session(client, token, hub_id)

    _, given = await answered_writing(client, session_id, "How long is leave?", ["Leave is 20 days [2]."])

    assert len(given) == 1
    [record] = await records(client)
    # The scores stand in the order of the quote numbers, the order of reading: the best sentence is the second.
    assert (record.end, record.reranking_model, record.reranking_scores) == ("answered", "fake-reranking", [BELOW, 0.7])


async def test_a_later_question_of_the_session_is_never_ended_by_the_relevance_limit(client: WikiClient):
    token, _, session_id = await handbook(client)
    await answered_writing(client, session_id, "handbook text", ["It is a handbook [1]."])
    below_the_relevance_limit(client)

    events, given = await answered_writing(client, session_id, "And how many days?", ["Handbook text [1]."])

    assert len(given) == 1
    assert [kind for kind, _ in told(events)] == ["sentence", "done"]
    assert [(r.end, r.reason, r.reranking_scores) for r in await records(client)] == [
        ("answered", None, [1.0]),
        ("answered", None, [BELOW]),
    ]


async def test_a_change_of_the_relevance_limit_holds_from_the_next_question_without_a_rebuild(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    _, given = await answered_writing(client, session_id, "What about holidays?", ["Handbook text [1]."])
    assert len(given) == 1

    await client.providers.set_relevance_limit(1.0)  # the worker does not run again: nothing is rebuilt
    client.providers.reranking.otherwise = 0.99
    _, given = await answered_writing(client, await start_session(client, token, hub_id), "What about holidays?", ["..."])

    assert given == []
    assert [(r.end, r.reason) for r in await records(client)] == [("answered", None), ("not_found", "unrelated")]
