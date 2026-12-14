"""An answer stops at the room the prompt leaves it: every answering model, on-premises or cloud, is asked for at most
`ANSWER_ROOM_TOKENS` tokens of answer, the room an Ollama model's context holds beside the prompt's limit. An answer
cut there is read as any answer is: its complete sentences are checked and shown, the unfinished last one is not, and
the question record and the asker's `done` event say it was cut. Through the clients each provider's request is built
with, and over the messages endpoint with fake answering models put in place through the providers registry."""

import pytest
from langchain_core.messages import AIMessageChunk, HumanMessage

from course_work.services.ai.factory import ANSWER_ROOM_TOKENS, Use, build_client
from tests.answers import handbook_with_page, shown
from tests.api import WikiClient, auth_header
from tests.chat import sse_events, start_session
from tests.fakes import cloud_provider
from tests.question_records import records


@pytest.fixture
def registered(tmp_path):
    """The provider of `kind` registered with its answering model `model`, beside the on-premises provider "local";
    the provider named `name`, that of `kind` by default."""

    def register(kind: str, model: str = "o3-mini", name: str | None = None):
        return cloud_provider(tmp_path, kind, model, name=name)

    return register


# What each provider's request names as the most tokens of answer, read from the request its client builds.
ASKED_FOR = {
    "openai": lambda client, m: client._get_request_payload(m)["max_completion_tokens"],
    "anthropic": lambda client, m: client._get_request_payload(m)["max_tokens"],
    "google": lambda client, m: client._prepare_request(m)["config"].max_output_tokens,
    "ollama": lambda client, m: client._chat_params(m)["options"]["num_predict"],
}


# Each a model its provider knows, whose own most tokens of answer is far more than the room: Anthropic's library
# otherwise asks for the model's own most, and for 4,096 of a model it does not know.
MODELS = {
    "openai": "gpt-4.1",
    "anthropic": "claude-sonnet-4-5-20250929",
    "google": "gemini-2.5-flash",
    "ollama": "qwen3:8b",
}


@pytest.mark.parametrize("kind", list(ASKED_FOR))
def test_every_answering_model_is_asked_for_at_most_the_room_the_prompt_leaves(registered, kind):
    client = build_client(registered(kind, MODELS[kind]), MODELS[kind], Use.answering)

    assert ASKED_FOR[kind](client, [HumanMessage("When does the office open?")]) == ANSWER_ROOM_TOKENS


def test_the_room_an_ollama_model_holds_beside_the_prompt_is_the_cap_of_its_answer(registered):
    client = build_client(registered("ollama"), "o3-mini", Use.answering)

    assert (client.num_predict, client.num_ctx - client.num_predict) == (ANSWER_ROOM_TOKENS, 16_500)


def test_the_embedding_model_is_asked_for_no_cap(registered):
    # Ollama's embedding client refuses any argument it does not know, a cap among them.
    client = build_client(registered("ollama", name="local"), "bge-m3", Use.embedding)

    assert not hasattr(client, "num_predict")


def writing(client: WikiClient, chunks: list[str], stop: dict | None = None) -> None:
    """The hub's answering model streams `chunks`, then, if given, a last chunk whose metadata is `stop`, as a
    provider says why the answer ended."""

    async def stream(messages):
        for chunk in chunks:
            yield AIMessageChunk(content=chunk)
        if stop is not None:
            yield AIMessageChunk(content="", response_metadata=stop)

    client.providers.local.answering = type("Writer", (), {"astream": staticmethod(stream)})()


async def asked(client: WikiClient, token: str, session_id: str) -> list[dict]:
    response = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "When does it open?"}
    )
    assert response.status_code == 200, response.text
    return sse_events(response.text)


OPENS = "The office opens at nine."
WHOLE = "The office opens at nine [1]. "
UNFINISHED = "Parking is free for"


async def test_an_answer_that_writes_past_the_cap_ends_there_and_shows_its_complete_sentences(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, OPENS)
    # Past the cap without a sentence ending, then a sentence the asker never gets.
    writing(client, [WHOLE, UNFINISHED] + [" and"] * ANSWER_ROOM_TOKENS + [". Lunch is at noon [1]."])

    events = await asked(client, token, session_id)

    [record] = await records(client)
    assert shown(events)[:-1] == [("sentence", OPENS, [1], [(1, OPENS)])]
    assert (events[-1]["type"], events[-1]["cut"], record.answer_cut) == ("done", True, True)
    assert "Lunch" not in record.answer


@pytest.mark.parametrize(
    "stop",
    [
        {"done_reason": "length"},
        {"stop_reason": "max_tokens"},
        {"finish_reason": "length"},
        {"finish_reason": "MAX_TOKENS"},
    ],
    ids=["ollama", "anthropic", "openai", "google"],
)
async def test_an_answer_its_provider_ended_at_the_cap_shows_its_complete_sentences_and_says_it_was_cut(
    client: WikiClient, stop
):
    token, _, _, session_id = await handbook_with_page(client, OPENS)
    writing(client, [WHOLE, UNFINISHED, " staff [1]"], stop)

    events = await asked(client, token, session_id)

    [record] = await records(client)
    assert shown(events)[:-1] == [("sentence", OPENS, [1], [(1, OPENS)])]
    assert (events[-1]["cut"], record.answer_cut, record.end.value) == (True, True, "answered")


@pytest.mark.parametrize("stop", [None, {"done_reason": "stop"}, {"stop_reason": "end_turn"}])
async def test_an_answer_under_the_cap_is_shown_whole_and_is_not_cut(client: WikiClient, stop):
    token, _, _, session_id = await handbook_with_page(client, OPENS)
    writing(client, [WHOLE, "It opens at nine [1]"], stop)

    events = await asked(client, token, session_id)

    [record] = await records(client)
    assert [e["content"] for e in events if e["type"] == "sentence"] == [
        OPENS,
        "It opens at nine",
    ]
    assert (events[-1]["cut"], record.answer_cut, record.end.value) == (False, False, "answered")


@pytest.mark.parametrize("last", ["It opens at nine [1].", "It opens at nine. [1]", "It opens at nine.[1] "])
async def test_a_last_sentence_finished_where_the_answer_was_cut_is_shown(client: WikiClient, last):
    token, _, _, session_id = await handbook_with_page(client, OPENS)
    writing(client, [WHOLE, last], {"done_reason": "length"})

    events = await asked(client, token, session_id)

    [record] = await records(client)
    assert [e["content"] for e in events if e["type"] == "sentence"] == [OPENS, "It opens at nine."]
    assert (events[-1]["cut"], record.answer_cut) == (True, True)


async def test_a_complete_sentence_of_a_cut_answer_is_checked_and_removed_as_any_answers(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, OPENS)
    client.providers.checking.table = {(OPENS, "It opens at ten."): 0.2}
    writing(client, [WHOLE, "It opens at ten [1]. ", UNFINISHED], {"done_reason": "length"})

    events = await asked(client, token, session_id)

    [record] = await records(client)
    # Its quote already shown, the removed sentence adds nothing the asker sees.
    assert shown(events)[:-1] == [("sentence", OPENS, [1], [(1, OPENS)])]
    assert client.providers.checking.asked[-1] == (OPENS, "It opens at ten.")
    assert record.removed == [
        {"text": "It opens at ten.", "quote_numbers": [1], "reason": "checking", "probability": 0.2}
    ]
    assert record.answer_cut is True


async def test_an_answer_cut_at_the_cap_is_not_remembered(client: WikiClient):
    token, hub_id, _, session_id = await handbook_with_page(client, OPENS)
    writing(client, [WHOLE, UNFINISHED], {"done_reason": "length"})
    await asked(client, token, session_id)

    await asked(client, token, await start_session(client, token, hub_id))

    assert [record.from_memory for record in await records(client)] == [False, False]


async def test_the_hub_administrator_reads_and_exports_that_an_answer_was_cut(client: WikiClient):
    token, hub_id, _, session_id = await handbook_with_page(client, OPENS)
    writing(client, [WHOLE, UNFINISHED], {"done_reason": "length"})
    await asked(client, token, session_id)

    records_of_the_hub = f"/hubs/{hub_id}/question-records"
    [read] = (await client.get(records_of_the_hub, headers=auth_header(token))).json()["records"]
    [exported] = (
        await client.get(f"{records_of_the_hub}/export", headers=auth_header(token), params={"format": "json"})
    ).json()

    assert (read["answer_cut"], exported["answer_cut"]) == (True, True)
