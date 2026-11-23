"""How long question records are kept: one period for the whole wiki, set by a system administrator, 365 days until
set. Each record is given the time until which it is kept when it is made, and the worker removes it once that time
has passed (GLOSSARY "Question record"), and with the last record asked under an acknowledgment of the AI notice
that is not its user's latest, the acknowledgment.

The period over the HTTP API; the records and acknowledgments, which have no screen, read from the database.
"""

from datetime import timedelta
from uuid import UUID

import pytest

from course_work.services.question_records import remove_past_their_time
from tests.api import WikiClient, add_first_system_administrator, add_user, auth_header, login, time_passes
from tests.hubs import add_member, create_hub, remove_member
from tests.test_ai_notice import acknowledge, acknowledgments, viewer_in_a_hub
from tests.test_archiving_hubs import archive
from tests.test_chat import add_indexed_page, ask, start_session
from tests.test_question_records import records

PERIOD = "/admin/question-records-period"


async def _set_period(client: WikiClient, token: str, days):
    return await client.put(PERIOD, json={"kept_days": days}, headers=auth_header(token))


async def test_the_period_is_365_days_until_set_and_only_a_system_administrator_reads_and_sets_it(
    client: WikiClient,
):
    await add_first_system_administrator(client, "root@example.com")
    root = await login(client, "root@example.com")
    boris = await add_user(client, "boris@example.com")
    await create_hub(client, root, hub_administrator_id=boris["id"])
    hub_administrator = await login(client, "boris@example.com")

    assert (await client.get(PERIOD, headers=auth_header(root))).json() == {"kept_days": 365}
    assert (await client.get(PERIOD, headers=auth_header(hub_administrator))).status_code == 403
    assert (await _set_period(client, hub_administrator, 7)).status_code == 403
    assert (await client.put(PERIOD, json={"kept_days": 7})).status_code == 401

    changed = await _set_period(client, root, 7)

    assert (changed.status_code, changed.json()) == (200, {"kept_days": 7})
    assert (await client.get(PERIOD, headers=auth_header(root))).json() == {"kept_days": 7}


@pytest.mark.parametrize("days", [0, 3651, None, "", 1.5])
async def test_a_period_outside_1_to_3650_whole_days_or_an_empty_one_is_refused(client: WikiClient, days):
    await add_first_system_administrator(client, "root@example.com")
    root = await login(client, "root@example.com")

    assert (await _set_period(client, root, days)).status_code == 422
    assert (await client.get(PERIOD, headers=auth_header(root))).json() == {"kept_days": 365}


async def test_a_record_is_kept_for_the_period_in_force_when_it_is_made_and_a_later_change_does_not_move_it(
    client: WikiClient,
):
    await add_first_system_administrator(client, "root@example.com")
    root = await login(client, "root@example.com")
    hub_id, _ = await add_indexed_page(client, root, "Handbook", "handbook text")
    session_id = await start_session(client, root, hub_id)
    first_asked_at = client.clock()
    await ask(client, root, session_id, "handbook text")

    await _set_period(client, root, 7)
    await time_passes(client, days=1)
    # The new period is a new AI notice, acknowledged before the next question.
    assert (await acknowledge(client, root)).status_code == 201
    await ask(client, root, session_id, "handbook text again")

    first, second = await records(client)
    assert first.kept_until == first_asked_at + timedelta(days=365)
    assert second.kept_until == first_asked_at + timedelta(days=1 + 7)


def ask_in_the_past(client: WikiClient) -> None:
    """Move the wiki's clock years back: the database removes a record only once its time has passed by its own clock
    (ADR-0018), so a test that sees one removed asks it long ago."""
    client.clock.pass_(days=-3 * 365)


async def run_the_removal(client: WikiClient) -> None:
    """What the worker does every hour of its own accord, at the test's clock."""
    async with client.sessions() as session:
        await remove_past_their_time(session, client.clock())


async def test_the_worker_removes_a_record_once_its_time_has_passed_and_nothing_removes_it_before(
    client: WikiClient,
):
    ask_in_the_past(client)
    await add_first_system_administrator(client, "root@example.com")
    root = await login(client, "root@example.com")
    hub_id, _ = await add_indexed_page(client, root, "Handbook", "handbook text")
    asker = await add_user(client, "asker@example.com")
    await add_member(client, root, hub_id, asker["id"], "viewer")
    token = await login(client, "asker@example.com")
    session_id = await start_session(client, token, hub_id)
    await ask(client, token, session_id, "handbook text")
    await time_passes(client, days=1)
    await ask(client, root, await start_session(client, root, hub_id), "handbook text later")
    first_kept_until = (await records(client))[0].kept_until

    # Neither the asker's leaving nor the hub's archiving touches a record within its time, nor stops its time running.
    assert (await client.delete(f"/chat/sessions/{session_id}", headers=auth_header(token))).status_code == 204
    assert (await remove_member(client, root, hub_id, asker["id"])).status_code == 204
    deactivated = await client.patch(f"/users/{asker['id']}", headers=auth_header(root), json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text
    assert (await archive(client, root, hub_id)).status_code == 200
    await time_passes(client, to=first_kept_until - timedelta(seconds=1))
    await run_the_removal(client)
    assert [r.question for r in await records(client)] == ["handbook text", "handbook text later"]

    await time_passes(client, to=first_kept_until)
    await run_the_removal(client)

    assert [r.question for r in await records(client)] == ["handbook text later"]


async def _acknowledged_at(client: WikiClient, user: dict) -> list:
    return [a.acknowledged_at for a in await acknowledgments(client) if a.user_id == UUID(user["id"])]


async def test_an_older_acknowledgment_stays_while_a_record_asked_under_it_remains_and_goes_with_the_last_one(
    client: WikiClient,
):
    ask_in_the_past(client)
    hub_id, _, asker, token = await viewer_in_a_hub(client, acknowledged=True)
    first_acknowledged_at = client.clock()
    session_id = await start_session(client, token, hub_id)
    await ask(client, token, session_id, "handbook text")
    await time_passes(client, days=10)
    await ask(client, token, session_id, "handbook text again")
    await time_passes(client, days=1)
    assert (await acknowledge(client, token)).status_code == 201
    second_acknowledged_at = client.clock()
    await ask(client, token, session_id, "handbook text once more")

    # The first record's time passes; the second, asked under the same acknowledgment, remains.
    await time_passes(client, to=first_acknowledged_at + timedelta(days=365))
    await run_the_removal(client)
    assert [r.question for r in await records(client)] == ["handbook text again", "handbook text once more"]
    assert await _acknowledged_at(client, asker) == [first_acknowledged_at, second_acknowledged_at]

    await time_passes(client, to=first_acknowledged_at + timedelta(days=375))
    await run_the_removal(client)

    assert [r.question for r in await records(client)] == ["handbook text once more"]
    assert await _acknowledged_at(client, asker) == [second_acknowledged_at]


async def test_an_older_acknowledgment_with_no_question_asked_under_it_goes_at_the_next_run_and_no_one_elses_does(
    client: WikiClient,
):
    hub_id, root, asker, token = await viewer_in_a_hub(client, acknowledged=True)
    other = await add_user(client, "other@example.com")
    await add_member(client, root, hub_id, other["id"], "viewer")
    other_token = await login(client, "other@example.com")
    # The other user asks under their first acknowledgment; the asker asks nothing under theirs.
    await ask(client, other_token, await start_session(client, other_token, hub_id), "handbook text")
    client.clock.pass_(minutes=1)
    assert (await acknowledge(client, token)).status_code == 201
    assert (await acknowledge(client, other_token)).status_code == 201
    other_acknowledged_at = await _acknowledged_at(client, other)

    await run_the_removal(client)

    assert await _acknowledged_at(client, asker) == [client.clock()]
    assert await _acknowledged_at(client, other) == other_acknowledged_at
    assert len(other_acknowledged_at) == 2


async def test_a_users_latest_acknowledgment_stays_after_deactivation_with_no_records_left(client: WikiClient):
    ask_in_the_past(client)
    hub_id, root, asker, token = await viewer_in_a_hub(client, acknowledged=True)
    acknowledged_at = client.clock()
    await ask(client, token, await start_session(client, token, hub_id), "handbook text")
    deactivated = await client.patch(f"/users/{asker['id']}", headers=auth_header(root), json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text

    await time_passes(client, days=400)
    await run_the_removal(client)

    assert await records(client) == []
    assert await _acknowledged_at(client, asker) == [acknowledged_at]


async def test_two_acknowledgments_at_the_same_moment_still_have_one_latest(client: WikiClient):
    _, root, asker, token = await viewer_in_a_hub(client, acknowledged=True)
    await _set_period(client, root, 30)
    # Acknowledged again at the very moment of the first: neither is the later by time.
    assert (await acknowledge(client, token)).status_code == 201

    await run_the_removal(client)

    [kept] = [a for a in await acknowledgments(client) if a.user_id == UUID(asker["id"])]
    notice = (await client.get("/ai-notice", headers=auth_header(token))).json()
    assert notice["acknowledged"] is (kept.kept_days == 30)
