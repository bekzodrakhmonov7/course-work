"""A number in square brackets that matches no passage given for the question is an invented passage number. It names
no passage and changes nothing the asker is sent; the question record keeps it, and a whole answer with one ends
"unsupported" (GLOSSARY "Invented passage number").

The answering model is fake: it writes the chunks each test gives it. Three passages are given for "zebra".
"""

import asyncio
from types import SimpleNamespace

from tests.api import WikiClient, auth_header
from tests.test_not_found import ask, records
from tests.test_question_records import ask_and_leave
from tests.test_the_answer_names_its_passages import zoo


async def test_an_answer_keeps_its_invented_numbers_in_the_question_record_in_order_and_each_once(client: WikiClient):
    token, session_id = await zoo(client)

    events, _ = await ask(client, token, session_id, "zebra", ["Stripes [2][9", "]. Lions [0], tigers [4] and [9]."])

    # Nothing else changes: the passage named is the only source and the answer is grounded.
    assert [s["number"] for s in events[-2]["sources"]] == [2]
    assert events[-1]["grounded"] is True
    [record] = await records(client)
    assert (record.named, record.invented) == ([2], [9, 0, 4])


async def test_a_whole_answer_with_an_invented_number_ends_unsupported_and_the_asker_sees_it_as_before(
    client: WikiClient,
):
    token, session_id = await zoo(client)

    events, _ = await ask(client, token, session_id, "zebra", ["Stripes [2] and spots [7]."])

    assert [e["type"] for e in events] == ["token", "sources", "done"]
    assert ([s["number"] for s in events[-2]["sources"]], events[-1]["grounded"]) == ([2], True)
    answer = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"][1]
    assert (answer["content"], answer["grounded"]) == ("Stripes [2] and spots [7].", True)
    [record] = await records(client)
    assert (record.end, record.reason, record.named, record.invented) == ("unsupported", None, [2], [7])


async def test_a_whole_answer_with_only_valid_numbers_ends_answered(client: WikiClient):
    token, session_id = await zoo(client)

    await ask(client, token, session_id, "zebra", ["Stripes [2] and [3]."])

    [record] = await records(client)
    assert (record.end, record.invented) == ("answered", [])


async def test_a_number_inside_code_is_not_kept_as_invented(client: WikiClient):
    token, session_id = await zoo(client)

    await ask(client, token, session_id, "zebra", ["Use `arr[7]`:\n\n```\nx[8] = 1\n```\n\nor [5]."])

    [record] = await records(client)
    assert (record.named, record.invented) == ([], [5])


async def test_an_answer_naming_no_passage_keeps_its_invented_numbers_and_stays_not_grounded(client: WikiClient):
    token, session_id = await zoo(client)

    events, _ = await ask(client, token, session_id, "zebra", ["Zebras are striped [12]."])

    assert (events[-2]["sources"], events[-1]["grounded"]) == ([], False)
    answer = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"][1]
    assert answer["content"] == "Zebras are striped [12]."
    [record] = await records(client)
    assert record.invented == [12]


async def test_not_found_keeps_no_invented_numbers(client: WikiClient):
    token, session_id = await zoo(client)

    await ask(client, token, session_id, "zebra", ["[[NOT FOUND: unanswered]] [7]"])

    [record] = await records(client)
    assert record.invented == []


async def test_a_stopped_question_keeps_the_invented_numbers_that_had_arrived(client: WikiClient):
    token, session_id = await zoo(client)

    async def answer_slowly(messages):
        yield SimpleNamespace(content="Stripes [2] and [6]")
        await asyncio.Event().wait()  # the rest never comes before the asker leaves

    client.providers.local.answering = SimpleNamespace(astream=answer_slowly)
    await asyncio.wait_for(ask_and_leave(client, token, session_id, "zebra"), timeout=10)

    # Stopped wins over unsupported.
    assert [(r.end, r.named, r.invented) for r in await records(client)] == [("stopped", [2], [6])]


async def test_a_failed_question_keeps_the_invented_numbers_that_had_arrived(client: WikiClient):
    token, session_id = await zoo(client)

    async def answer_then_fail(messages):
        yield SimpleNamespace(content="Stripes [4]")
        raise RuntimeError("502 the model went away")

    client.providers.local.answering = SimpleNamespace(astream=answer_then_fail)
    await client.post(f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "zebra"})

    # Failed wins over unsupported.
    assert [(r.end, r.invented) for r in await records(client)] == [("failed", [4])]
