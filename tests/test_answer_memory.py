"""Answer memory: the same first question of a chat session, in the same hub, asked while the documentation it was
answered from is unchanged, gets the identical answer at once, replayed without the answering or checking model. Its
key is the question as a gap normalises it, the hub, the answering, reranking and checking models, the prompt version
and the passage versions given; search runs on every question, so a changed page gives a new key and nothing needs
clearing. Only an answer that ended answered is remembered, and no longer than question records are kept.

Asked of the module that answers a question (`tests/answers.answered`), with the fake models of
`test_answers_built_from_quotes`.
"""

from dataclasses import replace
from datetime import timedelta

from sqlalchemy import func, select

from course_work.models import AnswerMemoryEntry
from course_work.services.rag import answering
from course_work.services.question_records import remove_past_their_time
from course_work.services.rag.answering import Done, Event
from tests.answers import answered_writing, handbook_with_page, ranked, session_of, told
from tests.api import WikiClient, auth_header, run_the_worker
from tests.chat import add_indexed_page, start_session
from tests.question_records import records

POLICY = "Staff must not share the door code. Visitors may park in the yard. Leave is 10 days a year."
WRITTEN = ["The door code is not to be shared [1]. Leave is 14 days [3]."]


async def asked_once(client: WikiClient):
    """A hub of `POLICY` whose first question "Door code?" was answered, its second sentence removed by the number
    rule; (token, hub, page, the events of that answer)."""
    token, hub_id, page_id, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Staff must not share the door code.", "Visitors may park in the yard.", "Leave is 10 days a year.")
    events, _ = await answered_writing(client, session_id, "Door code?", WRITTEN)
    assert [kind for kind, _ in told(events)] == ["sentence", "removed", "done"]
    return token, hub_id, page_id, events


async def ask_first(client: WikiClient, token: str, hub_id: str, question: str = "Door code?"):
    """`question` as the first of a new chat session; its events, what the answering model was given and the session."""
    session_id = await start_session(client, token, hub_id)
    events, given = await answered_writing(client, session_id, question, ["Something else entirely [1]."])
    return events, given, session_id


def without_ids(events: list[Event]) -> list[Event]:
    return [replace(e, message_id=None) if isinstance(e, Done) else e for e in events]


async def entries(client: WikiClient) -> int:
    async with client.sessions() as db:
        return await db.scalar(select(func.count()).select_from(AnswerMemoryEntry))


async def test_the_same_first_question_gets_the_identical_answer_from_memory_without_the_models(client: WikiClient):
    token, hub_id, _, first = await asked_once(client)
    client.providers.checking.asked.clear()

    events, given, session_id = await ask_first(client, token, hub_id, "  door CODE ?! ")

    assert without_ids(events) == without_ids(first)
    assert given == []
    assert client.providers.checking.asked == []
    [_, answer] = (await session_of(client, token, session_id))["messages"]
    assert answer["content"] == "The door code is not to be shared."
    assert [p["kind"] for p in answer["parts"]] == ["verified", "removed"]
    assert answer["grounded"] is True
    assert answer["model"] == {"provider": "local", "name": "local-answering", "location": "on_premises"}


async def test_a_question_record_is_written_for_an_answer_from_memory_and_says_so(client: WikiClient):
    token, hub_id, _, _ = await asked_once(client)

    await ask_first(client, token, hub_id)

    original, remembered = await records(client)
    assert (original.from_memory, remembered.from_memory) == (False, True)
    assert remembered.question == "Door code?"
    assert (remembered.end, remembered.reason) == ("answered", None)
    for field in ("answer", "named", "invented", "quotes", "removed", "found", "reranking_scores", "reranking_model",
                  "checking_model", "model", "provider", "location", "prompt_version"):
        assert getattr(remembered, field) == getattr(original, field), field
    assert (remembered.tokens_in, remembered.tokens_out) == (None, None)
    assert remembered.first_words_ms is not None and remembered.search_ms is not None


async def test_search_and_reranking_still_run_for_an_answer_from_memory(client: WikiClient):
    token, hub_id, _, _ = await asked_once(client)
    client.providers.reranking.asked.clear()

    await ask_first(client, token, hub_id)

    assert [query for query, _ in client.providers.reranking.asked] == ["Door code?"]


# ---------- the key ----------


async def test_another_question_is_not_served_from_memory(client: WikiClient):
    token, hub_id, _, _ = await asked_once(client)

    _, given, _ = await ask_first(client, token, hub_id, "Door code, please?")

    assert len(given) == 1


async def test_the_same_question_in_another_hub_is_not_served_from_memory(client: WikiClient):
    token, _, _, _ = await asked_once(client)
    other_hub, _ = await add_indexed_page(client, token, "Guide", POLICY)

    _, given, _ = await ask_first(client, token, other_hub)

    assert len(given) == 1


async def test_another_answering_model_is_not_served_from_memory(client: WikiClient):
    token, hub_id, _, _ = await asked_once(client)
    await client.providers.rename_default_answering_model("local-answering-2")

    _, given, _ = await ask_first(client, token, hub_id)

    assert len(given) == 1


async def test_another_reranking_model_is_not_served_from_memory(client: WikiClient):
    token, hub_id, _, _ = await asked_once(client)
    await client.providers._replace_default_model("reranking", name="fake-reranking-2")

    _, given, _ = await ask_first(client, token, hub_id)

    assert len(given) == 1


async def test_another_checking_model_is_not_served_from_memory(client: WikiClient):
    token, hub_id, _, _ = await asked_once(client)
    await client.providers._replace_default_model("verification", name="fake-checking-2")

    _, given, _ = await ask_first(client, token, hub_id)

    assert len(given) == 1


async def test_another_prompt_version_is_not_served_from_memory(client: WikiClient, monkeypatch):
    token, hub_id, _, _ = await asked_once(client)
    monkeypatch.setattr(answering, "PROMPT_VERSION", answering.PROMPT_VERSION + 1)

    _, given, _ = await ask_first(client, token, hub_id)

    assert len(given) == 1


async def test_once_the_page_is_edited_the_answer_is_made_anew(client: WikiClient):
    token, hub_id, page_id, _ = await asked_once(client)
    edited = await client.patch(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"content": POLICY + " Lunch is at noon."}
    )
    assert edited.status_code == 200, edited.text
    await run_the_worker(client)

    events, given, _ = await ask_first(client, token, hub_id)

    assert len(given) == 1
    [sentence, *_] = events
    assert (sentence.content, sentence.quote_numbers) == ("Something else entirely.", [1])
    assert [(q.number, q.content) for q in sentence.quotes] == [(1, "Staff must not share the door code.")]
    # The new answer is remembered in turn.
    _, given, _ = await ask_first(client, token, hub_id)
    assert given == []


# ---------- what is remembered and served ----------


async def test_a_follow_up_question_is_neither_served_from_memory_nor_remembered(client: WikiClient):
    token, hub_id, _, _ = await asked_once(client)
    session_id = await start_session(client, token, hub_id)
    await answered_writing(client, session_id, "Parking?", ["Visitors may park [2]."])

    _, given = await answered_writing(client, session_id, "Door code?", ["Something else [1]."])

    assert len(given) == 1
    assert (await records(client))[-1].from_memory is False
    assert await entries(client) == 2  # "Door code?" and "Parking?", each the first of its session


async def test_an_answer_not_found_is_not_remembered(client: WikiClient):
    token, hub_id, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Staff must not share the door code.")
    await answered_writing(client, session_id, "Door code?", ["The documentation does not say."])

    _, given, _ = await ask_first(client, token, hub_id)

    assert len(given) == 1
    assert await entries(client) == 1  # the second, which ended answered


async def test_an_answer_given_as_quotes_alone_without_the_checking_model_is_not_remembered(client: WikiClient):
    token, hub_id, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Staff must not share the door code.")
    client.providers.checking.unreachable = True
    events, _ = await answered_writing(client, session_id, "Door code?", ["Keep the code [1]."])
    assert [kind for kind, _ in told(events)] == ["unchecked", "done"]
    client.providers.checking.unreachable = False

    _, given, _ = await ask_first(client, token, hub_id)

    assert len(given) == 1


async def test_a_failed_answer_is_not_remembered(client: WikiClient):
    token, hub_id, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Staff must not share the door code.")
    client.providers.local.answering.fail = True
    resp = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "Door code?"}
    )
    assert resp.status_code == 200
    client.providers.local.answering.fail = False

    assert await entries(client) == 0


async def test_an_entry_is_kept_no_longer_than_the_question_record_it_was_made_with(client: WikiClient):
    # Asked long ago: the database removes a question record only once its time has passed by its own clock.
    client.clock.pass_(days=-3 * 365)
    await asked_once(client)
    [record] = await records(client)
    async with client.sessions() as db:
        [kept_until] = await db.scalars(select(AnswerMemoryEntry.kept_until))
    assert kept_until == record.kept_until

    async with client.sessions() as db:
        await remove_past_their_time(db, record.kept_until - timedelta(seconds=1))
    assert await entries(client) == 1
    async with client.sessions() as db:
        await remove_past_their_time(db, record.kept_until)
    assert await entries(client) == 0
