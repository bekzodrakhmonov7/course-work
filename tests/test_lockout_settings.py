"""The lockout as a wiki-wide setting: how many failed sign-ins in a row, inside which window, close sign-in for an
address, for how long, and how many unlock links one lockout allows. Five in 15 minutes, 15 minutes and three links
until a system administrator sets others.

Over the HTTP API, with a clock the test moves.
"""

import pytest

from tests.api import (
    PASSWORD,
    add_first_system_administrator,
    add_user,
    ask_for_unlock_link,
    auth_header,
    fail_to_sign_in,
    login,
    security_events,
    sign_in_from_elsewhere,
)

LOCKOUT = "/admin/lockout"
DEFAULTS = {"failed_sign_ins": 5, "window_minutes": 15, "lockout_minutes": 15, "unlock_links_per_lockout": 3}


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


async def _set(client, headers, **values):
    return await client.put(LOCKOUT, json={**DEFAULTS, **values}, headers=headers)


async def test_the_lockout_is_todays_until_set_and_only_a_system_administrator_reads_and_sets_it(client):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))

    assert (await client.get(LOCKOUT, headers=root)).json() == DEFAULTS
    assert (await client.get(LOCKOUT, headers=boris)).status_code == 403
    assert (await _set(client, boris, failed_sign_ins=3)).status_code == 403
    assert (await client.put(LOCKOUT, json=DEFAULTS)).status_code == 401

    changed = await _set(client, root, failed_sign_ins=3, window_minutes=30, lockout_minutes=60, unlock_links_per_lockout=1)

    wanted = {"failed_sign_ins": 3, "window_minutes": 30, "lockout_minutes": 60, "unlock_links_per_lockout": 1}
    assert (changed.status_code, changed.json()) == (200, wanted)
    assert (await client.get(LOCKOUT, headers=root)).json() == wanted


@pytest.mark.parametrize(
    "values, sentence",
    [
        ({"failed_sign_ins": 2}, "The failed sign-ins for a lockout must be a whole number from 3 to 20."),
        ({"failed_sign_ins": 21}, "The failed sign-ins for a lockout must be a whole number from 3 to 20."),
        ({"window_minutes": 0}, "The minutes failed sign-ins are counted in must be a whole number from 1 to 1440."),
        ({"lockout_minutes": 1441}, "The minutes a lockout lasts must be a whole number from 1 to 1440."),
        ({"unlock_links_per_lockout": 0}, "The unlock links per lockout must be a whole number from 1 to 10."),
        ({"failed_sign_ins": 4.5}, "The failed sign-ins for a lockout must be a whole number from 3 to 20."),
    ],
)
async def test_a_value_outside_its_bounds_is_refused_naming_them(client, values, sentence):
    root = await _root(client)

    refused = await _set(client, root, **values)

    assert (refused.status_code, refused.json()["detail"][0]["msg"]) == (422, sentence)
    assert (await client.get(LOCKOUT, headers=root)).json() == DEFAULTS


async def test_a_change_is_a_security_event_naming_the_old_and_new_values(client):
    root = await _root(client)

    await _set(client, root, failed_sign_ins=4, lockout_minutes=30)

    [event] = await security_events(client, type="lockout_set")
    assert (event["actor"]["email"], event["details"]) == (
        "root@example.com",
        {"failed_sign_ins_before": 5, "failed_sign_ins_after": 4, "lockout_minutes_before": 15, "lockout_minutes_after": 30},
    )


async def test_after_the_count_is_lowered_a_lockout_happens_at_the_new_count_for_the_new_length(client, clock):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await _set(client, root, failed_sign_ins=3, lockout_minutes=30)

    assert await fail_to_sign_in(client, "nina@example.com", 3) == [401, 401, 401]
    locked_out = await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)

    assert locked_out.status_code == 429
    assert "Please try again in 30 minutes" in locked_out.json()["detail"]
    [event] = await security_events(client, type="lockout_started")
    assert event["details"]["failed_sign_ins"] == 3
    clock.pass_(minutes=29)
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 429
    clock.pass_(minutes=1)
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_failures_spread_wider_than_a_shorter_window_do_not_close_the_address(client, clock):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await _set(client, root, window_minutes=5)

    # One every two minutes: each fifth comes 8 minutes after the first it would be counted with.
    for _ in range(6):
        assert (await sign_in_from_elsewhere(client, "nina@example.com")).status_code == 401
        clock.pass_(minutes=2)

    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_a_lockout_allows_as_many_unlock_links_as_set(client, mailer, clock):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await _set(client, root, unlock_links_per_lockout=1)
    await fail_to_sign_in(client, "nina@example.com", 5)
    sent = len(mailer.sent)

    await ask_for_unlock_link(client, "nina@example.com")
    clock.pass_(minutes=2)
    await ask_for_unlock_link(client, "nina@example.com")

    assert len(mailer.sent) == sent + 1
