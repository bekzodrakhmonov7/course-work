"""The prompt sent to the answering model is at most so many tokens, estimated (SR-12): over it, the oldest earlier
exchanges are left out first, then the worst of the chosen sentences given, each with its neighbours (those are in
tests/test_sentences_given_with_their_neighbours.py); the system prompt and the question asked now always stay, and
nothing is refused. The sentences left out are never quoted, their passages are not in the question record, and a
number past those given, which are numbered after the cut, is invented. An Ollama model is told to hold the longest
prompt and room for its answer, so it cuts nothing of it.
"""

import re
from uuid import UUID

import pytest

from course_work.config import get_settings
from course_work.services.ai.factory import ANSWER_ROOM_TOKENS, Use, build_client
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.rag.ai_retrieval import SYSTEM_PROMPT_TEMPLATE, datamarked, estimated_tokens
from tests.answers import ask_writing, handbook
from tests.accounts import sessions_as
from tests.api import WikiClient, add_first_system_administrator, auth_header, login
from tests.assistant import in_force, set_assistant
from tests.chat import NAMING_EVERY_PASSAGE, add_indexed_page, sources_of, sse_events, start_session
from tests.question_records import records

# A passage of about 800 tokens by the estimate.
FILLER = " ".join(["filler"] * 200)


def numbered(prompt: str) -> list[tuple[str, str]]:
    """The (number, text) of each sentence in the system prompt, as the model was sent it."""
    return re.findall(r'<sentence id="(\d+)">\n(.*?)\n</sentence>', prompt, flags=re.DOTALL)


def tokens_of(received: list[str]) -> int:
    return sum(estimated_tokens(text) for text in received)


async def test_long_sentences_are_left_out_from_the_worst_and_those_left_are_numbered_as_the_quotes_are(
    client: WikiClient, monkeypatch
):
    await add_first_system_administrator(client, "prompt-limit@test.com")
    token = await login(client, "prompt-limit@test.com")
    hub_id, _ = await add_indexed_page(client, token, "Notes", "|".join(f"note {i} {FILLER}" for i in range(8)))
    session_id = await start_session(client, token, hub_id)
    question = "note 7"
    found = await client.search_index.search(question, [UUID(hub_id)])
    best_first = [p.text for p in found]
    # Room for the system prompt, the question and about three and a half passages.
    limit = estimated_tokens(SYSTEM_PROMPT_TEMPLATE + question) + int(3.5 * estimated_tokens(datamarked(best_first[0])))
    in_force(monkeypatch, prompt_max_tokens=limit)
    model = client.providers.local.answering
    model.answer = NAMING_EVERY_PASSAGE

    resp = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": question}
    )

    assert resp.status_code == 200, resp.text
    prompt, asked = model.received
    assert asked == question
    given = numbered(prompt)
    count = len(given)
    assert len(best_first) == 8 and count == 3
    # The best sentences (each passage here is one), numbered from 1 in the order of reading, as the quotes are:
    # "note 0" is the page's first passage.
    as_read = sorted(best_first[:count], key=lambda note: int(note.split()[1]))
    assert given == [(str(i), datamarked(text)) for i, text in enumerate(as_read, 1)]
    assert tokens_of(model.received) <= limit
    next_passage = f'\n<passage>\n<sentence id="{count + 1}">\n{datamarked(best_first[count])}\n</sentence>\n</passage>'
    assert tokens_of(model.received) + estimated_tokens(next_passage) > limit
    # Nothing is refused: the answer arrives, its quotes the sentences given, in their numbers.
    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["sentence", "done"]
    assert [(s["number"], s["content"]) for s in sources_of(events)] == list(enumerate(as_read, 1))
    # The record keeps the passages whose sentences were given; a number past them names no sentence.
    [record] = await records(client)
    assert [p["passage_id"] for p in record.found] == [str(p.id) for p in found[:count]]
    assert record.named == list(range(1, count + 1))
    assert record.invented == list(range(count + 1, 9))
    assert record.end == "unsupported"


async def test_the_oldest_earlier_exchanges_are_left_out_before_any_passage(client: WikiClient, monkeypatch):
    token, _, session_id = await handbook(client)
    q1, a1 = " ".join(["first"] * 300), " ".join(["one"] * 300)
    q2, a2 = " ".join(["second"] * 250), " ".join(["two"] * 300)
    await ask_writing(client, token, session_id, q1, [a1 + " [1]"])
    await ask_writing(client, token, session_id, q2, [a2 + " [1]"])
    _, [whole] = await ask_writing(client, token, session_id, "Q3", ["Ac [1]"])
    system = whole[0].content
    assert [m.content for m in whole[1:]] == [datamarked(q1), datamarked(a1), datamarked(q2), datamarked(a2), "Q3"]
    kept = [datamarked(q2), datamarked(a2), "Q3", "Ac", "Q4"]

    # Room for all but the oldest exchange.
    in_force(monkeypatch, prompt_max_tokens=tokens_of([system, *kept]))
    events, [messages] = await ask_writing(client, token, session_id, "Q4", ["Ad [1]"])

    assert [m.content for m in messages] == [system, *kept]
    assert numbered(messages[0].content) == [("1", datamarked("handbook text"))]
    assert [e["type"] for e in events] == ["sentence", "done"]

    # One token less: the next oldest goes too, and the passage still stays.
    kept = ["Q3", "Ac", "Q4", "Ad", "Q5"]
    limit = tokens_of([system, datamarked(q2), datamarked(a2), *kept]) - 1
    in_force(monkeypatch, prompt_max_tokens=limit)
    _, [messages] = await ask_writing(client, token, session_id, "Q5", ["Ae [1]"])

    assert [m.content for m in messages] == [system, *kept]


async def test_a_limit_below_the_system_prompt_and_the_question_still_sends_them_and_refuses_nothing(
    client: WikiClient, monkeypatch
):
    token, _, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "Q1", ["Aa [1]"])
    in_force(monkeypatch, prompt_max_tokens=1)

    events, [messages] = await ask_writing(client, token, session_id, "handbook", ["It says [1]."])

    assert [type(m).__name__ for m in messages] == ["SystemMessage", "HumanMessage"]
    assert messages[-1].content == "handbook"
    assert numbered(messages[0].content) == []
    # With no sentence given, the answer names none: it shows no quote and ends "not found".
    assert [e["type"] for e in events] == ["not_found", "done"]
    assert sources_of(events) == []
    record = (await records(client))[-1]
    assert (record.end, record.named, record.invented, record.found) == ("not_found", [], [1], [])


# A passage in English and in Russian, and how many tokens each is datamarked, as the tokenizers of bge-m3 and of
# OpenAI's o200k_base counted them when the estimate was chosen. One token to every three characters counted 99 and 108.
MEASURED = [
    (
        "New employees request access to the build servers through the service desk. The request names the project, "
        "the manager who approves it, and the date access ends. Access is granted within two working days; until then, "
        "use the shared read-only account described on the Onboarding page (section 3.2).",
        {"bge-m3": 127, "o200k_base": 109},
    ),
    (
        "Новые сотрудники запрашивают доступ к серверам сборки через службу поддержки. В заявке указываются проект, "
        "руководитель, который её утверждает, и дата окончания доступа. Доступ выдаётся в течение двух рабочих дней; до "
        "этого используйте общую учётную запись только для чтения, описанную на странице «Адаптация» (раздел 3.2).",
        {"bge-m3": 149, "o200k_base": 157},
    ),
]


@pytest.mark.parametrize(("passage", "counted"), MEASURED, ids=["english", "russian"])
def test_the_estimate_of_a_datamarked_passage_is_no_less_than_the_tokens_measured(passage, counted):
    assert estimated_tokens(datamarked(passage)) >= max(counted.values())


async def test_an_ollama_answering_model_is_told_to_hold_the_prompt_budget_in_force_and_room_for_its_answer(
    client: WikiClient,
):
    token, hub_id, _ = await handbook(client)
    # As the worker's content scan is given it, and the api's answer alike.
    giver = ModelGiver(
        sessions_as(client.sessions, "worker"),
        data_keys=get_settings().required_data_keys(),
        build=build_client.__wrapped__,
    )
    assert (await giver.model(UUID(hub_id), Use.answering)).model.num_ctx == 16_500 + ANSWER_ROOM_TOKENS

    await set_assistant(client, auth_header(token), prompt_max_tokens=6000)

    assert (await giver.model(UUID(hub_id), Use.answering)).model.num_ctx == 6000 + ANSWER_ROOM_TOKENS
