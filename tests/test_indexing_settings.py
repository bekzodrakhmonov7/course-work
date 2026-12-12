"""How indexing is tuned, for the whole wiki, set by a system administrator: after how many minutes a delayed version is
noticed (15 until set), how many versions of a hub may wait (100), and the passage size and overlap (500 and 50 tokens).

Over the HTTP API. What a change does to the notice and to the waiting versions is tested with them
(tests/test_indexing_overview.py, tests/test_waiting_indexing_work_per_hub.py); the passage size here, with the fake
extractor, which splits text into passages of the size and overlap it is given, counted in words.
"""

import pytest

from tests.api import add_first_system_administrator, add_user, auth_header, login, run_the_worker, security_events
from tests.hubs import create_hub
from tests.indexing import found_passages
from tests.pages import create_page
from tests.wiki_wide_settings import setting_set

SETTINGS = "/admin/indexing-settings"
DEFAULTS = {
    "delay_notice_minutes": 15,
    "most_waiting_versions": 100,
    "passage_size_tokens": 500,
    "passage_overlap_tokens": 50,
}


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


async def test_the_defaults_hold_until_set_and_only_a_system_administrator_reads_and_sets_them(client):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))
    tuned = {
        "delay_notice_minutes": 30,
        "most_waiting_versions": 20,
        "passage_size_tokens": 300,
        "passage_overlap_tokens": 0,
    }

    assert (await client.get(SETTINGS, headers=root)).json() == DEFAULTS
    assert (await client.get(SETTINGS, headers=boris)).status_code == 403
    assert (await client.put(SETTINGS, json=tuned, headers=boris)).status_code == 403
    assert (await client.put(SETTINGS, json=tuned)).status_code == 401

    changed = await client.put(SETTINGS, json=tuned, headers=root)

    assert (changed.status_code, changed.json()) == (200, tuned)
    assert (await client.get(SETTINGS, headers=root)).json() == tuned


@pytest.mark.parametrize(
    "values, sentence",
    [
        ({"delay_notice_minutes": 0}, "The minutes before a delay is noticed must be a whole number from 1 to 1440."),
        ({"delay_notice_minutes": 1441}, "The minutes before a delay is noticed must be a whole number from 1 to 1440."),
        ({"most_waiting_versions": 0}, "The versions a hub may have waiting must be a whole number from 1 to 10000."),
        ({"most_waiting_versions": 1.5}, "The versions a hub may have waiting must be a whole number from 1 to 10000."),
        ({"passage_size_tokens": 99}, "The tokens of a passage must be a whole number from 100 to 1000."),
        ({"passage_size_tokens": 1001}, "The tokens of a passage must be a whole number from 100 to 1000."),
        ({"passage_overlap_tokens": -1}, "The tokens of the overlap must be a whole number from 0 to 500."),
        ({"passage_overlap_tokens": 501}, "The tokens of the overlap must be a whole number from 0 to 500."),
        (
            {"passage_size_tokens": 200, "passage_overlap_tokens": 200},
            "The overlap must be smaller than the passage size.",
        ),
    ],
)
async def test_a_value_out_of_its_bounds_or_an_overlap_not_smaller_than_the_size_is_refused_naming_why(
    client, values, sentence
):
    root = await _root(client)

    answer = await client.put(SETTINGS, json=DEFAULTS | values, headers=root)

    assert (answer.status_code, answer.json()["detail"][0]["msg"]) == (422, sentence)
    assert (await client.get(SETTINGS, headers=root)).json() == DEFAULTS


async def test_setting_them_is_a_security_event_naming_the_old_and_new_value_of_each_changed(client):
    root = await _root(client)

    await client.put(SETTINGS, json=DEFAULTS | {"passage_size_tokens": 300}, headers=root)

    [event] = await security_events(client, type="indexing_settings_set")
    assert (event["actor"]["email"], event["details"]) == (
        "root@example.com",
        {"passage_size_tokens_before": 500, "passage_size_tokens_after": 300},
    )


async def test_a_version_indexed_after_the_passage_size_changes_is_split_by_it_and_passages_made_before_stay(client):
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    hub_id = (await create_hub(client, token, "Tea"))["id"]
    before = " ".join(f"b{n}" for n in range(1, 151))
    await create_page(client, token, hub_id, "Before", content=before)
    await run_the_worker(client)

    await setting_set(client, SETTINGS, passage_size_tokens=100, passage_overlap_tokens=10)
    after = " ".join(f"a{n}" for n in range(1, 151))
    await create_page(client, token, hub_id, "After", content=after)
    await run_the_worker(client)

    assert sorted(await found_passages(client, hub_id)) == sorted(
        [
            " ".join(f"a{n}" for n in range(1, 101)),
            " ".join(f"a{n}" for n in range(91, 151)),
            before,
        ]
    )
