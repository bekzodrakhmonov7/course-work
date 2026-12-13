"""The password lengths as a wiki-wide setting: the shortest and the longest password that may be set, 12 and 128
characters until a system administrator sets others, never shorter than 8. The rule applies when a password is set,
never at sign-in, so a password set before a change keeps working.

Over the HTTP API with a recording mailer.
"""

import pytest

from tests.api import add_first_system_administrator, add_user, auth_header, login, security_events
from tests.password_reset import ask_for_reset_link, reset_password

RULE = "/admin/password-rule"
DEFAULTS = {"shortest": 12, "longest": 128}


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


async def _set(client, headers, **values):
    return await client.put(RULE, json={**DEFAULTS, **values}, headers=headers)


async def test_the_lengths_are_12_and_128_until_set_and_only_a_system_administrator_reads_and_sets_them(client):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))

    assert (await client.get(RULE, headers=root)).json() == DEFAULTS
    assert (await client.get(RULE, headers=boris)).status_code == 403
    assert (await _set(client, boris, shortest=8)).status_code == 403
    assert (await client.put(RULE, json=DEFAULTS)).status_code == 401

    changed = await _set(client, root, shortest=8, longest=64)

    assert (changed.status_code, changed.json()) == (200, {"shortest": 8, "longest": 64})
    assert (await client.get(RULE, headers=root)).json() == {"shortest": 8, "longest": 64}


@pytest.mark.parametrize(
    "values, sentence",
    [
        ({"shortest": 7}, "The shortest password must be a whole number from 8 to 64."),
        ({"shortest": 65}, "The shortest password must be a whole number from 8 to 64."),
        ({"longest": 63}, "The longest password must be a whole number from 64 to 1024."),
        ({"longest": 1025}, "The longest password must be a whole number from 64 to 1024."),
        ({"shortest": None}, "The shortest password must be a whole number from 8 to 64."),
    ],
)
async def test_a_length_outside_its_bounds_is_refused_naming_them(client, values, sentence):
    root = await _root(client)

    refused = await _set(client, root, **values)

    assert (refused.status_code, refused.json()["detail"][0]["msg"]) == (422, sentence)
    assert (await client.get(RULE, headers=root)).json() == DEFAULTS


async def test_a_change_is_a_security_event_naming_the_old_and_new_values(client):
    root = await _root(client)

    await _set(client, root, shortest=16)

    [event] = await security_events(client, type="password_rule_set")
    assert (event["actor"]["email"], event["details"]) == ("root@example.com", {"shortest_before": 12, "shortest_after": 16})


async def test_after_the_shortest_is_raised_a_shorter_new_password_is_refused_and_an_existing_one_still_signs_in(
    client, mailer
):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await _set(client, root, shortest=24)
    link = await ask_for_reset_link(client, mailer, "nina@example.com")

    # 23 characters: long enough before, too short now.
    refused = await reset_password(client, link, "a-newly-chosen-password")

    assert refused.status_code == 422
    assert refused.json()["detail"] == "The password must be at least 24 characters long"
    # The password set before the change, 20 characters long.
    assert await login(client, "nina@example.com")
    assert (await reset_password(client, link, "a-newly-chosen-password-x")).status_code == 204


async def test_after_the_shortest_is_lowered_a_password_of_the_new_length_is_taken(client, mailer):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await _set(client, root, shortest=8)
    link = await ask_for_reset_link(client, mailer, "nina@example.com")

    assert (await reset_password(client, link, "brisk-ox9")).status_code == 204
    assert await login(client, "nina@example.com", "brisk-ox9")


async def test_after_the_longest_is_lowered_a_longer_password_is_refused(client, mailer):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await _set(client, root, longest=64)
    link = await ask_for_reset_link(client, mailer, "nina@example.com")

    refused = await reset_password(client, link, "kv" * 32 + "k")

    assert (refused.status_code, refused.json()["detail"]) == (422, "The password must be at most 64 characters long")


async def test_anyone_signed_out_reads_the_lengths_in_force_for_the_forms_that_set_a_password(client):
    root = await _root(client)
    assert (await client.get("/auth/password-rule")).json() == DEFAULTS

    await _set(client, root, shortest=8, longest=64)

    read = await client.get("/auth/password-rule")
    assert (read.status_code, read.json()) == (200, {"shortest": 8, "longest": 64})
