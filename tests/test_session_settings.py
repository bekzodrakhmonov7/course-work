"""How long a session lasts: an idle time and a lifetime for the whole wiki, set by a system administrator; 30 minutes
and 12 hours until set, a lifetime never above 7 days. An existing session follows a change at its next check.

Over the HTTP API with a clock the test moves.
"""

import pytest

from tests.api import add_first_system_administrator, add_user, auth_header, login, security_events
from tests.two_step import sign_in

SESSIONS = "/admin/sessions"


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


async def _set(client, headers, idle_minutes, lifetime_hours):
    return await client.put(
        SESSIONS, json={"idle_minutes": idle_minutes, "lifetime_hours": lifetime_hours}, headers=headers
    )


async def test_the_times_are_30_minutes_and_12_hours_until_set_and_only_a_system_administrator_reads_and_sets_them(
    client,
):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))

    assert (await client.get(SESSIONS, headers=root)).json() == {"idle_minutes": 30, "lifetime_hours": 12}
    assert (await client.get(SESSIONS, headers=boris)).status_code == 403
    assert (await _set(client, boris, 60, 24)).status_code == 403
    assert (await client.put(SESSIONS, json={"idle_minutes": 60, "lifetime_hours": 24})).status_code == 401

    changed = await _set(client, root, 60, 24)

    assert (changed.status_code, changed.json()) == (200, {"idle_minutes": 60, "lifetime_hours": 24})
    assert (await client.get(SESSIONS, headers=root)).json() == {"idle_minutes": 60, "lifetime_hours": 24}


@pytest.mark.parametrize(
    "idle_minutes, lifetime_hours",
    [(0, 12), (1441, 12), (30, 0), (30, 169), (None, 12), (30, None), (1.5, 12), ("30", 12)],
)
async def test_an_idle_time_outside_1_to_1440_minutes_or_a_lifetime_outside_1_to_168_hours_is_refused(
    client, idle_minutes, lifetime_hours
):
    root = await _root(client)

    assert (await _set(client, root, idle_minutes, lifetime_hours)).status_code == 422
    assert (await client.get(SESSIONS, headers=root)).json() == {"idle_minutes": 30, "lifetime_hours": 12}


async def test_a_lifetime_over_7_days_is_refused_with_a_sentence_naming_the_bounds(client):
    root = await _root(client)

    refused = await _set(client, root, 30, 169)

    assert refused.json()["detail"][0]["msg"] == "The hours a session lasts must be a whole number from 1 to 168."


async def test_setting_the_times_is_a_security_event_naming_the_old_and_new_value_of_each_changed(client):
    root = await _root(client)

    await _set(client, root, 15, 8)
    await _set(client, root, 15, 4)

    second, first = await security_events(client, type="session_times_set")
    assert (first["actor"]["email"], first["details"]) == (
        "root@example.com",
        {"idle_minutes_before": 30, "idle_minutes_after": 15, "lifetime_hours_before": 12, "lifetime_hours_after": 8},
    )
    assert second["details"] == {"lifetime_hours_before": 8, "lifetime_hours_after": 4}


async def test_after_the_idle_time_is_shortened_a_session_idle_longer_is_refused_at_its_next_request(client, clock):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    nina = auth_header(await login(client, "nina@example.com"))
    clock.pass_(minutes=20)

    await _set(client, root, 10, 12)

    assert (await client.get("/auth/me", headers=nina)).status_code == 401
    assert (await client.get("/auth/me", headers=root)).status_code == 200


async def test_after_the_lifetime_is_shortened_an_older_session_ends_however_used(client, clock):
    await add_first_system_administrator(client, "root@example.com")
    await add_user(client, "nina@example.com")
    nina = auth_header(await login(client, "nina@example.com"))
    for _ in range(6):
        clock.pass_(minutes=25)
        assert (await client.get("/auth/me", headers=nina)).status_code == 200

    await _set(client, auth_header(await login(client, "root@example.com")), 30, 2)

    assert (await client.get("/auth/me", headers=nina)).status_code == 401


async def test_sign_in_gives_the_cookie_the_lifetime_in_force(client):
    root = await _root(client)
    await _set(client, root, 30, 24)
    await add_user(client, "nina@example.com")

    response = await sign_in(client, "nina@example.com")

    assert "max-age=86400" in response.headers["set-cookie"].lower()
