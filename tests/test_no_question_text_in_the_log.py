"""A system administrator reading the server's log never finds what was asked or answered, even when something fails
mid-answer: the asker sees the generic error, the log names only what kind of failure it was."""

import logging

import pytest
from httpx import AsyncClient

from tests.api import add_first_system_administrator, auth_header, login, security_events
from tests.test_chat import add_indexed_page, sse_events, start_session

QUESTION = "What is the salary of Jane Doe in accounting?"
# Postgres refuses a NUL in text: the answer, and the question record holding it, cannot be committed.
ANSWER = "Jane Doe earns a secret sum\x00 [1]."


async def ask(client: AsyncClient, email: str) -> tuple[str, str]:
    await add_first_system_administrator(client, email)
    token = await login(client, email)
    hub_id, _ = await add_indexed_page(client, token, "Pay", "salary of Jane Doe")
    session_id = await start_session(client, token, hub_id)
    return token, session_id


async def send(client: AsyncClient, token: str, session_id: str) -> list[dict]:
    response = await client.post(
        f"/chat/sessions/{session_id}/messages",
        headers={**auth_header(token), "Accept": "text/event-stream"},
        json={"content": QUESTION},
    )
    assert response.status_code == 200, response.text
    return sse_events(response.text)


def assert_no_text_in(log: str) -> None:
    assert "Jane Doe" not in log
    assert "salary" not in log
    assert "secret sum" not in log


async def test_when_the_answer_and_its_record_cannot_be_committed_neither_question_nor_answer_is_logged(
    client: AsyncClient, caplog: pytest.LogCaptureFixture
):
    token, session_id = await ask(client, "log-commit@test.com")
    client.providers.local.answering.answer = [ANSWER]

    with caplog.at_level(logging.DEBUG):
        events = await send(client, token, session_id)

    assert events[-1] == {
        "type": "error",
        "content": "An internal error occurred. Please try again.",
        "model": {"provider": "local", "name": "local-answering", "location": "on_premises"},
    }
    assert caplog.records  # the failures are logged, as their kind
    assert_no_text_in(caplog.text)


@pytest.mark.parametrize("model", ["answering", "embedding"])
async def test_when_a_provider_fails_quoting_the_question_no_question_text_is_logged(
    client: AsyncClient, caplog: pytest.LogCaptureFixture, model: str
):
    token, session_id = await ask(client, f"log-provider-{model}@test.com")
    getattr(client.providers.local, model).fail = True

    with caplog.at_level(logging.DEBUG):
        events = await send(client, token, session_id)

    assert events[-1]["type"] == "error"
    assert caplog.records
    assert_no_text_in(caplog.text)


async def test_a_failure_of_the_answering_model_is_one_provider_error_event_with_its_provider_and_model_only(
    client: AsyncClient,
):
    token, session_id = await ask(client, "provider-error@test.com")
    client.providers.local.answering.fail = True

    await send(client, token, session_id)

    [event] = await security_events(client, type="provider_error")
    assert (event["actor"]["email"], event["hub"]["name"], event["outcome"]) == ("provider-error@test.com", "Pay hub", "failure")
    assert (event["object_type"], event["object_id"], event["details"]) == ("provider", "local", {"model": "local-answering"})
    assert_no_text_in(str(event))
