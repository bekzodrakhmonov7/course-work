"""What the assistant is given and waits for, for the whole wiki, set by a system administrator: the exchanges sent
with a question, the sentences given and the neighbours to each side of them, the prompt's token budget, the longest
question, and the waits for the answering model's first token and between tokens. Until set, each is what the
installation used before; the neighbours, the measured two to each side.

Over the HTTP API: each change holds from the next question.
"""

import pytest

from tests.answers import ask_writing, handbook
from tests.api import add_first_system_administrator, add_user, auth_header, login, security_events
from tests.chat import ask

ASSISTANT = "/admin/assistant"

DEFAULTS = {
    "chat_exchanges_sent": 3,
    "sentences_given": 10,
    "neighbours_each_side": 2,
    "prompt_max_tokens": 16_500,
    "question_max_chars": 2000,
    "answer_first_token_wait_seconds": 120,
    "answer_between_tokens_wait_seconds": 60,
}


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


async def test_the_values_are_todays_until_set_and_only_a_system_administrator_reads_and_sets_them(client):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))
    changed_values = {**DEFAULTS, "chat_exchanges_sent": 5, "answer_first_token_wait_seconds": 90}

    assert (await client.get(ASSISTANT, headers=root)).json() == DEFAULTS
    assert (await client.get(ASSISTANT, headers=boris)).status_code == 403
    assert (await client.put(ASSISTANT, json=changed_values, headers=boris)).status_code == 403
    assert (await client.put(ASSISTANT, json=changed_values)).status_code == 401

    changed = await client.put(ASSISTANT, json=changed_values, headers=root)

    assert (changed.status_code, changed.json()) == (200, changed_values)
    assert (await client.get(ASSISTANT, headers=root)).json() == changed_values


@pytest.mark.parametrize(
    "name, value, sentence",
    [
        ("chat_exchanges_sent", -1, "The exchanges sent with a question must be a whole number from 0 to 20."),
        ("chat_exchanges_sent", 21, "The exchanges sent with a question must be a whole number from 0 to 20."),
        ("sentences_given", 0, "The sentences given must be a whole number from 1 to 50."),
        ("sentences_given", 51, "The sentences given must be a whole number from 1 to 50."),
        ("neighbours_each_side", -1, "The neighbours to each side must be a whole number from 0 to 3."),
        ("neighbours_each_side", 4, "The neighbours to each side must be a whole number from 0 to 3."),
        ("prompt_max_tokens", 999, "The prompt's token budget must be a whole number from 1000 to 200000."),
        ("prompt_max_tokens", 200_001, "The prompt's token budget must be a whole number from 1000 to 200000."),
        ("question_max_chars", 99, "The longest question allowed must be a whole number from 100 to 20000."),
        ("question_max_chars", 20_001, "The longest question allowed must be a whole number from 100 to 20000."),
        ("answer_first_token_wait_seconds", 4, "The wait for the first token must be a whole number from 5 to 600."),
        ("answer_first_token_wait_seconds", 601, "The wait for the first token must be a whole number from 5 to 600."),
        ("answer_between_tokens_wait_seconds", 4, "The wait between tokens must be a whole number from 5 to 300."),
        ("answer_between_tokens_wait_seconds", 1.5, "The wait between tokens must be a whole number from 5 to 300."),
        ("question_max_chars", None, "The longest question allowed must be a whole number from 100 to 20000."),
    ],
)
async def test_a_value_out_of_its_bounds_is_refused_with_a_sentence_naming_them(client, name, value, sentence):
    root = await _root(client)

    refused = await client.put(ASSISTANT, json={**DEFAULTS, name: value}, headers=root)

    assert (refused.status_code, refused.json()["detail"][0]["msg"]) == (422, sentence)
    assert (await client.get(ASSISTANT, headers=root)).json() == DEFAULTS


async def test_setting_them_is_a_security_event_naming_the_old_and_new_value_of_each_changed(client):
    root = await _root(client)

    changed = {**DEFAULTS, "sentences_given": 8, "neighbours_each_side": 1, "question_max_chars": 500}
    await client.put(ASSISTANT, json=changed, headers=root)

    [event] = await security_events(client, type="assistant_set")
    assert (event["actor"]["email"], event["details"]) == (
        "root@example.com",
        {
            "sentences_given_before": 10,
            "sentences_given_after": 8,
            "neighbours_each_side_before": 2,
            "neighbours_each_side_after": 1,
            "question_max_chars_before": 2000,
            "question_max_chars_after": 500,
        },
    )


async def test_after_the_longest_question_is_lowered_a_longer_one_is_refused_with_its_length_and_the_box_is_told(
    client,
):
    token, _, session_id = await handbook(client)
    admin = auth_header(token)

    await client.put(ASSISTANT, json={**DEFAULTS, "question_max_chars": 100}, headers=admin)

    refused = await ask(client, token, session_id, "x" * 101)
    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        "A question can be at most 100 characters long. This one is 101.",
    )
    assert (await ask(client, token, session_id, "x" * 100)).status_code == 200
    assert (await client.get("/chat/limits", headers=admin)).json() == {"question_max_chars": 100}


async def test_a_question_longer_than_before_is_answered_once_the_longest_is_raised(client):
    token, _, session_id = await handbook(client)

    await client.put(ASSISTANT, json={**DEFAULTS, "question_max_chars": 5000}, headers=auth_header(token))

    assert (await ask(client, token, session_id, "x" * 5000)).status_code == 200


async def test_after_the_exchanges_sent_change_the_next_question_is_given_that_many(client):
    token, _, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "Q1", ["Aa [1]."])
    await ask_writing(client, token, session_id, "Q2", ["Ab [1]."])

    await client.put(ASSISTANT, json={**DEFAULTS, "chat_exchanges_sent": 1}, headers=auth_header(token))
    _, [messages] = await ask_writing(client, token, session_id, "Q3", ["Ac [1]."])

    assert [m.content for m in messages[1:]] == ["Q2", "Ab.", "Q3"]
