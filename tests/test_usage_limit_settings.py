"""How much the assistant may be used, for the whole wiki, set by a system administrator: the questions one person may
post a minute, and the tokens a person and a hub may use a UTC day. Until set, each is what the installation used
before.

Over the HTTP API: each change holds from the next question.
"""

import pytest

from tests.answers import handbook
from tests.api import add_first_system_administrator, add_user, auth_header, login, security_events
from tests.chat import ask

LIMITS = "/admin/usage-limits"

DEFAULTS = {"questions_per_minute": 20, "user_daily_tokens": 200_000, "hub_daily_tokens": 2_000_000}


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


def _reports(client, tokens: int) -> None:
    client.providers.local.answering.usage = {"input_tokens": tokens, "output_tokens": 0, "total_tokens": tokens}


async def test_the_limits_are_todays_until_set_and_only_a_system_administrator_reads_and_sets_them(client):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))
    changed_values = {"questions_per_minute": 5, "user_daily_tokens": 50_000, "hub_daily_tokens": 400_000}

    assert (await client.get(LIMITS, headers=root)).json() == DEFAULTS
    assert (await client.get(LIMITS, headers=boris)).status_code == 403
    assert (await client.put(LIMITS, json=changed_values, headers=boris)).status_code == 403
    assert (await client.put(LIMITS, json=changed_values)).status_code == 401

    changed = await client.put(LIMITS, json=changed_values, headers=root)

    assert (changed.status_code, changed.json()) == (200, changed_values)
    assert (await client.get(LIMITS, headers=root)).json() == changed_values


@pytest.mark.parametrize(
    "name, value, sentence",
    [
        ("questions_per_minute", 0, "The questions per minute must be a whole number from 1 to 600."),
        ("questions_per_minute", 601, "The questions per minute must be a whole number from 1 to 600."),
        ("user_daily_tokens", 999, "A person's daily tokens must be a whole number from 1000 to 100000000."),
        ("user_daily_tokens", "5000", "A person's daily tokens must be a whole number from 1000 to 100000000."),
        ("hub_daily_tokens", 999, "A hub's daily tokens must be a whole number from 1000 to 1000000000."),
        ("hub_daily_tokens", 1_000_000_001, "A hub's daily tokens must be a whole number from 1000 to 1000000000."),
    ],
)
async def test_a_limit_out_of_its_bounds_is_refused_with_a_sentence_naming_them(client, name, value, sentence):
    root = await _root(client)

    refused = await client.put(LIMITS, json={**DEFAULTS, name: value}, headers=root)

    assert (refused.status_code, refused.json()["detail"][0]["msg"]) == (422, sentence)
    assert (await client.get(LIMITS, headers=root)).json() == DEFAULTS


async def test_setting_them_is_a_security_event_naming_the_old_and_new_value_of_each_changed(client):
    root = await _root(client)

    await client.put(LIMITS, json={**DEFAULTS, "hub_daily_tokens": 1_000_000}, headers=root)

    [event] = await security_events(client, type="usage_limits_set")
    assert (event["actor"]["email"], event["details"]) == (
        "root@example.com",
        {"hub_daily_tokens_before": 2_000_000, "hub_daily_tokens_after": 1_000_000},
    )


async def test_after_the_questions_per_minute_are_lowered_the_next_question_past_them_is_refused(client):
    token, _, session_id = await handbook(client)

    await client.put(LIMITS, json={**DEFAULTS, "questions_per_minute": 2}, headers=auth_header(token))
    statuses = [(await ask(client, token, session_id, "Q?")).status_code for _ in range(3)]

    assert statuses == [200, 200, 429]


@pytest.mark.parametrize("quota, code", [("user_daily_tokens", "user_daily_tokens"), ("hub_daily_tokens", "hub_daily_tokens")])
async def test_after_a_daily_quota_is_lowered_the_next_question_past_it_is_refused_and_the_usage_page_shows_it(
    client, quota, code
):
    token, _, session_id = await handbook(client)
    _reports(client, 1_500)
    assert (await ask(client, token, session_id, "handbook text")).status_code == 200

    await client.put(LIMITS, json={**DEFAULTS, quota: 1_000}, headers=auth_header(token))
    refused = await ask(client, token, session_id, "handbook text")

    assert (refused.status_code, refused.json()["code"]) == (429, code)
    today = (await client.get("/admin/usage", headers=auth_header(token))).json()["today"]
    assert today[quota] == 1_000
