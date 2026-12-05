"""A system administrator sets the period of restoring: for how many days a deleted page can be restored.

One whole number of days for the whole wiki, from 1 to 365, 30 until it is set. A deletion's date is
worked out once, from the period in force when the page is deleted, and a change of the period applies
to deletions made after it. Over the HTTP API, with the helpers of tests/test_deleted_pages.py.
"""

from datetime import timedelta

import pytest

from tests.api import WikiClient, as_json, auth_header, time_passes
from tests.hubs import add_member, hub_with_two_editors
from tests.pages import create_page, delete_page, deleted_pages, restore_page

PERIOD = "/admin/period-of-restoring"


async def _set_period(client: WikiClient, token: str, days):
    return await client.put(PERIOD, json={"restorable_days": days}, headers=auth_header(token))


async def test_the_period_is_30_days_until_set_and_only_a_system_administrator_reads_and_sets_it(client: WikiClient):
    ctx = await hub_with_two_editors(client)
    hub_id, root, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    # Boris, an editor of _hub, is made a hub administrator: sign-in is limited to 5 a test.
    await add_member(client, root, hub_id, ctx["ids"]["boris"], "admin")
    hub_administrator = ctx["tokens"]["boris"]

    assert (await client.get(PERIOD, headers=auth_header(root))).json() == {"restorable_days": 30}
    for token in (hub_administrator, ann):
        assert (await client.get(PERIOD, headers=auth_header(token))).status_code == 403
        assert (await _set_period(client, token, 7)).status_code == 403
    assert (await client.put(PERIOD, json={"restorable_days": 7})).status_code == 401

    changed = await _set_period(client, root, 7)

    assert (changed.status_code, changed.json()) == (200, {"restorable_days": 7})
    assert (await client.get(PERIOD, headers=auth_header(root))).json() == {"restorable_days": 7}


@pytest.mark.parametrize("days", [1, 365])
async def test_1_and_365_days_are_accepted(client: WikiClient, days):
    ctx = await hub_with_two_editors(client)

    assert (await _set_period(client, ctx["tokens"]["admin"], days)).json() == {"restorable_days": days}


@pytest.mark.parametrize("days", [0, 366, None, "", 1.5])
async def test_a_period_outside_1_to_365_whole_days_or_an_empty_one_is_refused(client: WikiClient, days):
    ctx = await hub_with_two_editors(client)
    root = ctx["tokens"]["admin"]

    assert (await _set_period(client, root, days)).status_code == 422
    assert (await client.get(PERIOD, headers=auth_header(root))).json() == {"restorable_days": 30}


async def test_after_the_period_is_shortened_a_page_deleted_before_keeps_its_date(client: WikiClient):
    ctx = await hub_with_two_editors(client)
    hub_id, root, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    page = await create_page(client, ann, hub_id, "Before")
    deleted_at = client.clock()
    await delete_page(client, ann, hub_id, page)

    await _set_period(client, root, 1)
    await time_passes(client, days=29)

    (entry,) = (await deleted_pages(client, root, hub_id)).json()
    assert entry["restorable_until"] == as_json(deleted_at + timedelta(days=30))
    assert (await restore_page(client, root, hub_id, page)).status_code == 200


async def test_after_the_period_is_lengthened_a_page_deleted_before_is_refused_once_its_own_date_has_passed(
    client: WikiClient,
):
    ctx = await hub_with_two_editors(client)
    hub_id, root, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    page = await create_page(client, ann, hub_id, "Before")
    await delete_page(client, ann, hub_id, page)

    await _set_period(client, root, 365)
    await time_passes(client, days=30)

    assert (await deleted_pages(client, root, hub_id)).json() == []
    assert (await restore_page(client, root, hub_id, page)).status_code == 404


async def test_a_page_deleted_after_the_change_gets_the_new_period_which_every_member_is_told(client: WikiClient):
    ctx = await hub_with_two_editors(client)
    hub_id, root, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    assert (await client.get("/auth/me", headers=auth_header(ann))).json()["restorable_days"] == 30
    await _set_period(client, root, 7)
    page = await create_page(client, ann, hub_id, "After")
    deleted_at = client.clock()

    await delete_page(client, ann, hub_id, page)

    # The confirmation of deleting works out its date from what "who am I" says.
    assert (await client.get("/auth/me", headers=auth_header(ann))).json()["restorable_days"] == 7
    (entry,) = (await deleted_pages(client, root, hub_id)).json()
    assert entry["restorable_until"] == as_json(deleted_at + timedelta(days=7))
    await time_passes(client, days=7)
    assert (await restore_page(client, root, hub_id, page)).status_code == 404
