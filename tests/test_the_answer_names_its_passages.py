"""Every statement an answer takes from a passage ends with the passage's number, such as [2]. The asker is sent only
the passages the answer named, each with its number; an answer that names none is not grounded and has no sources
(GLOSSARY "Source").

The answering model is fake: it writes the chunks each test gives it, as a model following the prompt would.
"""

import asyncio
from types import SimpleNamespace
from uuid import UUID

from course_work.services.rag.ai_retrieval import datamarked
from tests.api import WikiClient, add_first_system_administrator, auth_header, login
from tests.test_chat import add_indexed_page, start_session
from tests.test_not_found import ask, records
from tests.test_question_records import ask_and_leave

# Three passages, found in this order for the question "zebra" by the fake embedding and the word search.
PASSAGES = "zebra|lion|tiger"


async def zoo(client: WikiClient) -> tuple[str, str]:
    """A hub with one page of three passages and a chat session in it; returns (token, session id)."""
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Zoo", PASSAGES)
    return token, await start_session(client, token, hub_id)


async def test_the_prompt_asks_for_the_number_of_the_passage_after_every_statement_taken_from_it(client: WikiClient):
    token, session_id = await zoo(client)

    _, [messages] = await ask(client, token, session_id, "zebra", ["Answer"])

    prompt = messages[0].content
    assert "End every statement you take from a passage with the number of that passage in square brackets" in prompt
    assert "[2][5]" in prompt
    assert "A statement that says what the passages do not tell carries no number" in prompt


async def given(client: WikiClient, session_id: str, token: str) -> list[str]:
    """The texts of the passages a question "zebra" gives the model, by their numbers from 1."""
    detail = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()
    return [p.text for p in await client.search_index.search("zebra", [UUID(detail["hub_id"])])]


async def test_an_answer_naming_passages_is_sent_and_stored_with_those_passages_only_numbered_in_order(
    client: WikiClient,
):
    token, session_id = await zoo(client)
    passages = await given(client, session_id, token)

    events, _ = await ask(client, token, session_id, "zebra", ["Stripes [3", "]. Also [1][3] and", " [7]."])

    # The tokens as the model wrote them; the sources after the last of them.
    assert [e["type"] for e in events] == ["token", "token", "token", "sources", "done"]
    assert "".join(e["content"] for e in events if e["type"] == "token") == "Stripes [3]. Also [1][3] and [7]."
    expected = [(1, passages[0]), (3, passages[2])]
    assert [(s["number"], s["content"]) for s in events[3]["sources"]] == expected
    assert events[4]["grounded"] is True
    answer = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"][1]
    assert [(s["number"], s["content"]) for s in answer["sources"]] == expected
    assert answer["grounded"] is True
    [record] = await records(client)
    assert record.named == [1, 3]


async def test_an_answer_naming_no_passage_is_not_grounded_and_has_no_sources(client: WikiClient):
    token, session_id = await zoo(client)

    events, _ = await ask(client, token, session_id, "zebra", ["Zebras are striped [0], see [12]."])

    assert [(e["type"], e.get("sources"), e.get("grounded")) for e in events] == [
        ("token", None, None),
        ("sources", [], None),
        ("done", None, False),
    ]
    answer = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"][1]
    assert (answer["content"], answer["sources"], answer["grounded"]) == ("Zebras are striped [0], see [12].", [], False)
    [record] = await records(client)
    assert record.named == []


async def test_not_found_is_neither_grounded_nor_not_grounded_and_names_nothing(client: WikiClient):
    token, session_id = await zoo(client)

    events, _ = await ask(client, token, session_id, "zebra", ["[[NOT FOUND: unanswered]]"])

    assert [(e["type"], e.get("grounded")) for e in events] == [("token", None), ("done", None)]
    answer = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"][1]
    assert (answer["sources"], answer["grounded"]) == ([], None)
    [record] = await records(client)
    assert record.named == []


async def test_a_stopped_question_keeps_the_passages_named_in_what_had_arrived(client: WikiClient):
    token, session_id = await zoo(client)

    async def answer_slowly(messages):
        yield SimpleNamespace(content="Stripes [2] and [1]")
        await asyncio.Event().wait()  # the rest never comes before the asker leaves

    client.providers.local.answering = SimpleNamespace(astream=answer_slowly)
    await asyncio.wait_for(ask_and_leave(client, token, session_id, "zebra"), timeout=10)

    assert [(r.end, r.named) for r in await records(client)] == [("stopped", [1, 2])]


async def test_a_failed_question_keeps_the_passages_named_in_what_had_arrived(client: WikiClient):
    token, session_id = await zoo(client)

    async def answer_then_fail(messages):
        yield SimpleNamespace(content="Stripes [3]")
        raise RuntimeError("502 the model went away")

    client.providers.local.answering = SimpleNamespace(astream=answer_then_fail)
    await client.post(f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "zebra"})

    assert [(r.end, r.named) for r in await records(client)] == [("failed", [3])]


async def test_earlier_answers_go_to_the_model_without_their_passage_numbers(client: WikiClient):
    token, session_id = await zoo(client)
    await ask(client, token, session_id, "zebra", ["Stripes [1]. Lions [2][3], tigers [9]."])

    _, [messages] = await ask(client, token, session_id, "Make it shorter", ["Stripes [1]."])

    assert [m.content for m in messages[1:]] == ["zebra", datamarked("Stripes. Lions, tigers [9]."), "Make it shorter"]


async def test_a_number_in_code_names_no_passage_and_is_sent_again_as_written(client: WikiClient):
    token, session_id = await zoo(client)
    code = "Stripes [2]. Use `arr[1]` or ``a`[3]``:\n\n```python\nx[3] = 1\n```\n"
    events, _ = await ask(client, token, session_id, "zebra", [code])

    assert [s["number"] for s in events[1]["sources"]] == [2]
    [record] = await records(client)
    assert record.named == [2]

    _, [messages] = await ask(client, token, session_id, "Make it shorter", ["Stripes [2]."])

    assert messages[2].content == datamarked(code.replace(" [2]", ""))
