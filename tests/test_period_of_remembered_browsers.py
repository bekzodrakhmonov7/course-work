"""A system administrator sets how long browsers are remembered: 1 to 30 days, or not at all (ADR-0011).

Over the HTTP API, as tests/test_remembered_browsers.py, whose helpers these tests use.
"""

import pytest

from tests.api import WikiClient, add_system_administrator, add_user, security_events, signed_in, time_passes
from tests.two_step import SETTINGS, add_user_with_remembered_browser, code_of, sign_in_from_browser


def code_needed(days: int | None) -> dict:
    return {"detail": "Enter the code from your authenticator.", "code": "code_needed", "remembered_browser_days": days}


async def set_period(client: WikiClient, header: dict, days):
    return await client.put(SETTINGS, json={"remembered_browser_days": days}, headers=header)


async def system_administrator(client: WikiClient) -> dict:
    return await signed_in(client, await add_system_administrator(client, "root@example.com"))


async def test_the_period_is_7_days_on_a_fresh_database_and_only_a_system_administrator_reads_and_changes_it(
    client,
):
    root = await system_administrator(client)
    nina = await signed_in(client, await add_user(client, "nina@example.com"))

    assert (await client.get(SETTINGS, headers=root)).json() == {"requirement": "optional", "remembered_browser_days": 7}
    assert (await set_period(client, nina, 3)).status_code == 403
    assert (await client.put(SETTINGS, json={"remembered_browser_days": 3})).status_code == 401

    changed = await set_period(client, root, 3)

    assert changed.status_code == 200, changed.text
    assert changed.json() == {"requirement": "optional", "remembered_browser_days": 3}
    assert (await client.get(SETTINGS, headers=root)).json() == changed.json()
    [recorded] = await security_events(client, type="remembered_browsers_period_set")
    assert (recorded["actor"]["email"], recorded["details"]) == (
        "root@example.com",
        {"remembered_browser_days_before": 7, "remembered_browser_days_after": 3},
    )
    for days in (1, 30):
        assert (await set_period(client, root, days)).json()["remembered_browser_days"] == days


@pytest.mark.parametrize("days", [0, 31, 1.5])
async def test_a_period_outside_1_to_30_whole_days_is_refused(client, days):
    root = await system_administrator(client)

    assert (await set_period(client, root, days)).status_code == 422
    assert (await client.get(SETTINGS, headers=root)).json()["remembered_browser_days"] == 7


async def test_changing_the_requirement_leaves_the_period_as_it_is_and_the_other_way_round(client):
    root = await system_administrator(client)
    await set_period(client, root, 3)

    relaxed = await client.put(SETTINGS, json={"requirement": "optional"}, headers=root)
    assert relaxed.json() == {"requirement": "optional", "remembered_browser_days": 3}

    off = await set_period(client, root, None)
    assert off.json() == {"requirement": "optional", "remembered_browser_days": None}
    both = await client.put(SETTINGS, json={"requirement": "optional", "remembered_browser_days": 14}, headers=root)
    assert both.json() == {"requirement": "optional", "remembered_browser_days": 14}


# What the period does at sign-in


async def test_with_the_period_at_1_day_a_token_two_days_old_is_refused_and_one_from_an_hour_ago_works(client):
    root = await system_administrator(client)
    _, _, old = await add_user_with_remembered_browser(client, "nina@example.com")
    await time_passes(client, days=2)
    _, _, fresh = await add_user_with_remembered_browser(client, "omar@example.com")
    await time_passes(client, hours=1)
    # Under the seven days both count.
    assert (await sign_in_from_browser(client, "nina@example.com", browser=old)).status_code == 200

    assert (await set_period(client, root, 1)).status_code == 200

    assert (await sign_in_from_browser(client, "nina@example.com", browser=old)).json() == code_needed(1)
    assert (await sign_in_from_browser(client, "omar@example.com", browser=fresh)).status_code == 200


async def test_lengthening_the_period_to_30_days_makes_a_token_from_day_10_work(client):
    root = await system_administrator(client)
    _, _, token = await add_user_with_remembered_browser(client, "nina@example.com")
    await time_passes(client, days=10)
    assert (await sign_in_from_browser(client, "nina@example.com", browser=token)).json() == code_needed(7)

    assert (await set_period(client, root, 30)).status_code == 200

    assert (await sign_in_from_browser(client, "nina@example.com", browser=token)).status_code == 200
    client.clock.pass_(days=21)
    assert (await sign_in_from_browser(client, "nina@example.com", browser=token)).json() == code_needed(30)


async def test_with_remembering_off_every_token_is_refused_and_a_right_code_with_the_request_to_remember_returns_none(
    client,
):
    root = await system_administrator(client)
    _, secret, token = await add_user_with_remembered_browser(client, "nina@example.com")

    assert (await set_period(client, root, None)).status_code == 200

    recorded = (await security_events(client, type="remembered_browsers_period_set"))[0]
    assert (recorded["actor"]["email"], recorded["details"]) == (
        "root@example.com",
        {"remembered_browser_days_before": 7, "remembered_browser_days_after": None},
    )
    assert (await sign_in_from_browser(client, "nina@example.com", browser=token)).json() == code_needed(None)
    with_code = await sign_in_from_browser(client, "nina@example.com", code=code_of(client, secret), remember=True, browser=token)
    assert with_code.status_code == 200, with_code.text
    assert with_code.json()["remembered_browser_token"] is None


async def test_switching_remembering_on_again_does_not_bring_back_a_browser_whose_time_has_passed(client):
    root = await system_administrator(client)
    _, _, old = await add_user_with_remembered_browser(client, "nina@example.com")
    await time_passes(client, days=6)
    _, _, fresh = await add_user_with_remembered_browser(client, "omar@example.com")
    assert (await set_period(client, root, None)).status_code == 200
    await time_passes(client, days=2)

    assert (await set_period(client, root, 7)).status_code == 200

    assert (await sign_in_from_browser(client, "nina@example.com", browser=old)).json() == code_needed(7)
    assert (await sign_in_from_browser(client, "omar@example.com", browser=fresh)).status_code == 200
