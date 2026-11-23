"""A question the hub does not answer ends "not found": the asker sees one fixed sentence naming the hub, and the
question record keeps the reason (GLOSSARY "Not found").

The answering model is fake: it writes the chunks each test gives it, as a model following the prompt would.
"""

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from course_work.models import QuestionRecord
from course_work.services.rag.ai_retrieval import datamarked
from tests.api import WikiClient, add_first_system_administrator, auth_header, login, run_the_worker, token_of
from tests.hubs import create_hub
from tests.test_a_hubs_model_policy import CLOUD_EMBEDDING
from tests.test_chat import add_indexed_page, sse_events, start_session
from tests.test_every_model_is_asked_of_one_module import ask as ask_in
from tests.test_index_status import Hub, _hub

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


async def test_an_answer_that_begins_with_the_mark_reaches_the_asker_as_the_sentence_without_sources(
    client: WikiClient,
):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "Kas yra atostogos?", ["[[NOT FO", "UND: unrelated]]"])

    assert [e["type"] for e in events] == ["token", "done"]
    assert events[0]["content"] == SENTENCE
    assert await stored(client, token, session_id) == [
        ("user", "Kas yra atostogos?", None),
        ("assistant", SENTENCE, []),
    ]
    [record] = await records(client)
    assert (record.end, record.reason, record.answer) == ("not_found", "unrelated", SENTENCE)


@pytest.mark.parametrize(
    "chunks",
    [
        ["[[NOT FOUND: unanswered]]"],
        ["[[NOT FOUND: no idea]]"],
        ["[[NOT FOUND: unrelated]]", " The handbook says nothing of it."],
        ["[[NOT FOUND: unrelated"],
        ["[[NOT FOUND]]"],
    ],
    ids=["unanswered", "another reason", "text after it", "never closed", "no reason"],
)
async def test_a_mark_naming_unanswered_or_malformed_ends_not_found_unanswered_and_nothing_the_model_wrote_arrives(
    client: WikiClient, chunks: list[str]
):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "What about holidays?", chunks)

    assert [(e["type"], e["content"]) for e in events] == [("token", SENTENCE), ("done", None)]
    # The question reached the model that decided it, so the sentence carries that model's label (FR-19).
    assert events[-1]["model"] == {"provider": "local", "name": "local-answering", "location": "on_premises"}
    [record] = await records(client)
    assert (record.end, record.reason, record.model) == ("not_found", "unanswered", "local-answering")


@pytest.mark.parametrize(
    "chunks",
    [["[[NOT FOUND : unrelated]]"], ["[[Not ", "found: unrelated]]"], ["[[ not  FOUND:UNRELATED ]]"]],
    ids=["space before the colon", "other letter case", "spaces and capitals"],
)
async def test_a_mark_written_loosely_at_the_beginning_ends_not_found_with_the_reason_it_names(
    client: WikiClient, chunks: list[str]
):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "What about holidays?", chunks)

    assert [(e["type"], e["content"]) for e in events] == [("token", SENTENCE), ("done", None)]
    [record] = await records(client)
    assert (record.end, record.reason) == ("not_found", "unrelated")


async def test_a_mark_later_in_the_answer_never_closed_is_cut_out_to_the_end(client: WikiClient):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "handbook", ["The handbook says", " [[NOT FOUND: unr", "elated"])

    answer = "".join(e["content"] for e in events if e["type"] == "token")
    assert answer == "The handbook says "
    assert (await stored(client, token, session_id))[1][:2] == ("assistant", answer)
    [record] = await records(client)
    assert (record.end, record.answer) == ("answered", answer)


async def test_a_model_that_writes_nothing_leaves_an_answer_naming_no_passage(client: WikiClient):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "handbook", [])

    assert [(e["type"], e.get("sources"), e.get("grounded")) for e in events] == [
        ("sources", [], None),
        ("done", None, False),
    ]
    assert (await stored(client, token, session_id))[1] == ("assistant", "", [])


async def test_a_mark_after_the_answer_has_begun_is_cut_out_and_the_question_is_answered(client: WikiClient):
    token, _, session_id = await handbook(client)

    events, _ = await ask(
        client, token, session_id, "handbook", ["The handbook ", "says [[NOT ", "FOUND: unrelated]]", " yes."]
    )

    assert [e["type"] for e in events][-2:] == ["sources", "done"]
    answer = "".join(e["content"] for e in events if e["type"] == "token")
    assert answer == "The handbook says  yes."
    assert (await stored(client, token, session_id))[1][:2] == ("assistant", answer)
    [record] = await records(client)
    assert (record.end, record.reason, record.answer) == ("answered", None, answer)


async def test_after_the_held_back_beginning_the_answer_arrives_as_the_model_writes_it(client: WikiClient):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "handbook", ["[", "1] The", " handbook", " says", " [[N"])

    assert [(e["type"], e.get("content")) for e in events] == [
        ("token", "[1] The"),
        ("token", " handbook"),
        ("token", " says"),
        ("token", " "),
        ("token", "[[N"),  # held back as the beginning of a mark until the answer ended without one
        ("sources", None),
        ("done", None),
    ]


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
    assert [(e["type"], e["content"]) for e in sse_events(resp.text)] == [("token", sentence), ("done", None)]
    assert client.providers.local.answering.received == []  # no model is asked in a hub with no passage
    assert (await stored(client, token, session_id))[1] == ("assistant", sentence, [])
    [record] = await records(client)
    assert (record.end, record.reason, record.model, record.found) == ("not_found", "unrelated", None, [])


async def test_the_prompt_keeps_the_model_to_the_sources_and_the_session_and_teaches_the_mark(client: WikiClient):
    token, _, session_id = await handbook(client)

    _, [messages] = await ask(client, token, session_id, "handbook", ["Answer"])

    prompt = messages[0].content
    assert "Answer only from the passages in the context and from your own earlier answers" in prompt
    assert "Add nothing of your own" in prompt
    assert "[[NOT FOUND: unrelated]] when nothing in the passages relates to the question" in prompt
    assert "[[NOT FOUND: unanswered]] when the passages relate to the question but do not answer it" in prompt


async def test_a_later_request_about_an_earlier_answer_goes_to_the_model_with_the_session_and_is_answered(
    client: WikiClient,
):
    token, _, session_id = await handbook(client)
    await ask(client, token, session_id, "What about holidays?", ["[[NOT FOUND: unanswered]]"])
    await ask(client, token, session_id, "What does the handbook say?", ["It says a lot; of holidays nothing."])

    events, [messages] = await ask(client, token, session_id, "Make it shorter", ["A lot."])

    assert [(type(m).__name__, m.content) for m in messages[1:]] == [
        ("HumanMessage", datamarked("What about holidays?")),
        ("AIMessage", datamarked(SENTENCE)),
        ("HumanMessage", datamarked("What does the handbook say?")),
        ("AIMessage", datamarked("It says a lot; of holidays nothing.")),
        ("HumanMessage", "Make it shorter"),
    ]
    assert [e["type"] for e in events] == ["token", "sources", "done"]
    assert [(r.end, r.reason) for r in await records(client)] == [
        ("not_found", "unanswered"),
        ("answered", None),  # answered in part
        ("answered", None),
    ]


# ---------- the closeness limit: the first step, without the model (docs/adr/0016) ----------
# The fake embedding gives equal texts equal vectors and others vectors far apart, so a question that is not the
# page's own text lies farther than 0.01 from it and within 2, the largest cosine distance.

FAR = 0.01
EVERYTHING_IS_NEAR = 2.0


def closeness_limit(client: WikiClient, limit: float | None):
    client.providers.set_closeness_limit(limit)


async def test_a_first_question_far_from_every_passage_and_sharing_no_word_ends_unrelated_without_the_model(
    client: WikiClient
):
    closeness_limit(client, FAR)
    token, _, session_id = await handbook(client)

    events, given = await ask(client, token, session_id, "What about holidays?", ["Holidays are..."])

    assert given == []
    assert [(e["type"], e["content"]) for e in events] == [("token", SENTENCE), ("done", None)]
    assert (await stored(client, token, session_id))[1] == ("assistant", SENTENCE, [])
    [record] = await records(client)
    assert (record.end, record.reason, record.model, record.answer) == ("not_found", "unrelated", None, SENTENCE)
    [found] = record.found
    assert found["distance"] > FAR and (found["meaning_place"], found["word_place"]) == (1, None)


@pytest.mark.parametrize(
    ("question", "limit"),
    [
        ("Holidays in the handbook?", FAR),
        ("What about holidays?", EVERYTHING_IS_NEAR),
        ("What about holidays?", None),
    ],
    ids=["far, but word search found a passage", "within the limit", "no limit"],
)
async def test_a_first_question_the_limit_does_not_end_goes_to_the_model(
    client: WikiClient, question: str, limit: float | None
):
    closeness_limit(client, limit)
    token, _, session_id = await handbook(client)

    events, given = await ask(client, token, session_id, question, ["The handbook says nothing of holidays."])

    assert len(given) == 1
    assert [e["type"] for e in events] == ["token", "sources", "done"]


async def test_a_later_question_of_the_session_is_never_ended_by_the_limit(client: WikiClient):
    closeness_limit(client, FAR)
    token, _, session_id = await handbook(client)
    await ask(client, token, session_id, "handbook text", ["It is a handbook."])

    events, given = await ask(client, token, session_id, "What about holidays?", ["[[NOT FOUND: unanswered]]"])

    assert len(given) == 1
    assert [(r.end, r.reason) for r in await records(client)] == [("answered", None), ("not_found", "unanswered")]


async def test_a_change_of_the_limit_holds_from_the_next_question_without_a_rebuild(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    _, given = await ask(client, token, session_id, "What about holidays?", ["Nothing of holidays."])
    assert len(given) == 1

    closeness_limit(client, FAR)  # the worker does not run again: nothing is rebuilt
    _, given = await ask(client, token, await start_session(client, token, hub_id), "What about holidays?", ["..."])

    assert given == []
    assert [(r.end, r.reason) for r in await records(client)] == [("answered", None), ("not_found", "unrelated")]


async def test_a_question_takes_the_limit_of_the_embedding_model_its_hubs_passages_are_made_by(client: WikiClient):
    closeness_limit(client, FAR)  # the default embedding model's; the cloud one has none
    tea = await _hub(client)
    token = token_of(tea.admin)
    created = await create_hub(client, token, "Coffee", policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    coffee = Hub(client, created["id"], tea.admin, tea.admin, tea.admin)
    for hub in (tea, coffee):
        await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)

    assert [e["type"] for e in await ask_in(client, tea, "What about holidays?")] == ["token", "done"]
    assert [e["type"] for e in await ask_in(client, coffee, "What about holidays?")] == ["token", "sources", "done"]


async def test_a_mark_after_leading_white_space_is_still_at_the_beginning(client: WikiClient):
    token, _, session_id = await handbook(client)

    events, _ = await ask(client, token, session_id, "hello", ["\n ", "[[NOT FOUND: unrelated]]\n"])

    assert [e.get("content") for e in events] == [SENTENCE, None]
    [record] = await records(client)
    assert (record.end, record.reason) == ("not_found", "unrelated")
