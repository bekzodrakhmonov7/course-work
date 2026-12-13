"""Two wiki-wide settings that keep a flood out: how many requests one network address may send a minute (100 until
set, never fewer than 10), and the shortest time between two emailed links of a kind to one user (one minute until
set). Each holds from the next request, without a restart.

Over the HTTP API with a recording mailer and a clock the test moves.
"""

import pytest

from tests.api import (
    add_first_system_administrator,
    add_user,
    ask_for_unlock_link,
    auth_header,
    fail_to_sign_in,
    from_elsewhere,
    login,
    security_events,
)
from tests.password_reset import request_reset

REQUEST_LIMIT = "/admin/request-limit"
LINK_INTERVAL = "/admin/link-interval"


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


@pytest.mark.parametrize(
    "path, defaults, changed",
    [(REQUEST_LIMIT, {"per_minute": 100}, {"per_minute": 30}), (LINK_INTERVAL, {"minutes": 1}, {"minutes": 10})],
)
async def test_each_is_todays_until_set_and_only_a_system_administrator_reads_and_sets_it(
    client, path, defaults, changed
):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))

    assert (await client.get(path, headers=root)).json() == defaults
    assert (await client.get(path, headers=boris)).status_code == 403
    assert (await client.put(path, json=changed, headers=boris)).status_code == 403
    assert (await client.put(path, json=changed)).status_code == 401

    answer = await client.put(path, json=changed, headers=root)

    assert (answer.status_code, answer.json()) == (200, changed)
    assert (await client.get(path, headers=root)).json() == changed


@pytest.mark.parametrize(
    "path, value, sentence",
    [
        (REQUEST_LIMIT, {"per_minute": 9}, "The requests per minute from one address must be a whole number from 10 to 10000."),
        (REQUEST_LIMIT, {"per_minute": 10001}, "The requests per minute from one address must be a whole number from 10 to 10000."),
        (LINK_INTERVAL, {"minutes": 0}, "The minutes between two emailed links must be a whole number from 1 to 60."),
        (LINK_INTERVAL, {"minutes": 61}, "The minutes between two emailed links must be a whole number from 1 to 60."),
    ],
)
async def test_a_value_outside_its_bounds_is_refused_naming_them(client, path, value, sentence):
    root = await _root(client)

    refused = await client.put(path, json=value, headers=root)

    assert (refused.status_code, refused.json()["detail"][0]["msg"]) == (422, sentence)


@pytest.mark.parametrize(
    "path, changed, event_type, details",
    [
        (REQUEST_LIMIT, {"per_minute": 30}, "request_limit_set", {"per_minute_before": 100, "per_minute_after": 30}),
        (LINK_INTERVAL, {"minutes": 10}, "link_interval_set", {"minutes_before": 1, "minutes_after": 10}),
    ],
)
async def test_a_change_is_a_security_event_naming_the_old_and_new_value(client, path, changed, event_type, details):
    root = await _root(client)

    await client.put(path, json=changed, headers=root)

    [event] = await security_events(client, type=event_type)
    assert (event["actor"]["email"], event["details"]) == ("root@example.com", details)


async def test_after_the_request_limit_is_lowered_requests_past_it_from_one_address_are_refused(client):
    root = await _root(client)

    assert (await client.put(REQUEST_LIMIT, json={"per_minute": 10}, headers=root)).status_code == 200

    async with from_elsewhere(client) as someone:
        answers = [(await someone.get("/health")).status_code for _ in range(11)]
    assert answers == [200] * 10 + [429]


async def test_after_the_link_interval_changes_a_second_reset_link_inside_it_is_not_sent(client, mailer, clock):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await client.put(LINK_INTERVAL, json={"minutes": 10}, headers=root)
    await request_reset(client, "nina@example.com")
    sent = len(mailer.sent)

    clock.pass_(minutes=9)
    await request_reset(client, "nina@example.com")
    assert len(mailer.sent) == sent
    clock.pass_(minutes=1)
    await request_reset(client, "nina@example.com")
    assert len(mailer.sent) == sent + 1


async def test_after_the_link_interval_changes_a_second_unlock_link_inside_it_is_not_sent(client, mailer, clock):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await client.put(LINK_INTERVAL, json={"minutes": 5}, headers=root)
    await fail_to_sign_in(client, "nina@example.com", 5)
    await ask_for_unlock_link(client, "nina@example.com")
    sent = len(mailer.sent)

    clock.pass_(minutes=4)
    await ask_for_unlock_link(client, "nina@example.com")
    assert len(mailer.sent) == sent
    clock.pass_(minutes=1)
    await ask_for_unlock_link(client, "nina@example.com")
    assert len(mailer.sent) == sent + 1
