"""Five failed sign-ins in a row close sign-in for an email address for a while (ADR-0009).

Over the HTTP API, with a clock the test moves. Every sign-in here comes from
a client address of its own, because one client address may sign in only five
times a minute.
"""

import asyncio

from sqlalchemy import select

from course_work.models import FailedSignIns
from tests.api import LOCKED_OUT, PASSWORD, WRONG_PASSWORD, add_user, security_events
from tests.api import fail_to_sign_in
from tests.api import sign_in_from_elsewhere


async def test_four_failed_sign_ins_leave_the_address_open_and_the_fifth_closes_it(client):
    await add_user(client, "nina@example.com")
    await add_user(client, "omar@example.com")

    assert await fail_to_sign_in(client, "nina@example.com", 4) == [401, 401, 401, 401]
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200

    # The fifth failed sign-in is itself answered as any failed sign-in.
    assert await fail_to_sign_in(client, "omar@example.com", 5) == [401, 401, 401, 401, 401]
    with_the_right_password = await sign_in_from_elsewhere(client, "omar@example.com", PASSWORD)
    with_a_wrong_password = await sign_in_from_elsewhere(client, "omar@example.com")

    assert with_the_right_password.status_code == 429
    assert with_the_right_password.json() == LOCKED_OUT
    assert with_a_wrong_password.status_code == 429
    assert with_a_wrong_password.json() == LOCKED_OUT


async def test_failures_from_different_client_addresses_and_in_different_letter_case_count_together(client):
    await add_user(client, "nina@example.com")

    for typed in ("nina@example.com", "NINA@example.com", "Nina@Example.Com", "nina@EXAMPLE.com", "nIna@example.com"):
        assert (await sign_in_from_elsewhere(client, typed)).status_code == 401

    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 429
    assert (await sign_in_from_elsewhere(client, "NINA@EXAMPLE.COM", PASSWORD)).json() == LOCKED_OUT


async def test_a_successful_sign_in_clears_the_count(client):
    await add_user(client, "nina@example.com")
    await fail_to_sign_in(client, "nina@example.com", 4)
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200

    assert await fail_to_sign_in(client, "nina@example.com", 4) == [401, 401, 401, 401]

    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_failures_spread_over_more_than_15_minutes_do_not_close_the_address(client, clock):
    await add_user(client, "nina@example.com")

    # One every four minutes: each fifth comes 16 minutes after the first it would be counted with.
    for _ in range(8):
        assert (await sign_in_from_elsewhere(client, "nina@example.com")).status_code == 401
        clock.pass_(minutes=4)

    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_five_failures_inside_15_minutes_close_the_address(client, clock):
    await add_user(client, "nina@example.com")

    # The fifth comes 14 minutes after the first.
    for _ in range(5):
        assert (await sign_in_from_elsewhere(client, "nina@example.com")).status_code == 401
        clock.pass_(minutes=3, seconds=30)

    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 429


async def test_a_lockout_ends_by_itself_after_15_minutes_and_attempts_during_it_do_not_move_its_end(client, clock):
    await add_user(client, "nina@example.com")
    await fail_to_sign_in(client, "nina@example.com", 5)

    clock.pass_(minutes=14, seconds=59)
    assert await fail_to_sign_in(client, "nina@example.com", 3) == [429, 429, 429]
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 429
    clock.pass_(seconds=1)

    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_after_a_lockout_the_count_starts_from_nothing(client, clock):
    await add_user(client, "nina@example.com")
    await fail_to_sign_in(client, "nina@example.com", 5)
    clock.pass_(minutes=15)

    assert await fail_to_sign_in(client, "nina@example.com", 4) == [401, 401, 401, 401]

    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_an_unknown_and_a_deactivated_users_address_are_answered_exactly_as_an_active_users(client):
    await add_user(client, "active@example.com")
    await add_user(client, "deactivated@example.com", is_active=False)

    def shown(answer):
        return answer.status_code, answer.content, sorted(answer.headers.items())

    answers = {
        address: [shown(await sign_in_from_elsewhere(client, address)) for _ in range(7)]
        for address in ("active@example.com", "deactivated@example.com", "nobody@example.com")
    }

    assert [status for status, _, _ in answers["active@example.com"]] == [401, 401, 401, 401, 401, 429, 429]
    assert answers["deactivated@example.com"] == answers["active@example.com"]
    assert answers["nobody@example.com"] == answers["active@example.com"]


async def test_a_deactivated_users_right_password_counts_as_a_failed_sign_in(client):
    await add_user(client, "deactivated@example.com", is_active=False)

    answers = [(await sign_in_from_elsewhere(client, "deactivated@example.com", PASSWORD)).status_code for _ in range(6)]

    assert answers == [403, 403, 403, 403, 403, 429]


async def test_of_many_wrong_passwords_sent_at_the_same_moment_only_five_are_judged(client):
    await add_user(client, "nina@example.com")

    answers = await asyncio.gather(*(sign_in_from_elsewhere(client, "nina@example.com") for _ in range(12)))

    # The rest meet the lockout: no sixth guess is tested.
    assert sorted(answer.status_code for answer in answers) == [401] * 5 + [429] * 7


async def test_a_right_password_sent_with_many_wrong_ones_does_not_undo_the_lockout_they_start(client):
    await add_user(client, "nina@example.com")
    await fail_to_sign_in(client, "nina@example.com", 4)

    passwords = [WRONG_PASSWORD] * 3 + [PASSWORD] + [WRONG_PASSWORD] * 3
    answers = await asyncio.gather(*(sign_in_from_elsewhere(client, "nina@example.com", password) for password in passwords))

    right = answers.pop(3).status_code
    wrong = sorted(answer.status_code for answer in answers)
    # Either the right password was judged first, and the six wrong ones then counted from nothing,
    # or a wrong one came first, was the fifth failure, and everything after it met the lockout.
    assert (right, wrong) in [(200, [401] * 5 + [429]), (429, [401] + [429] * 5)]
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).json() == LOCKED_OUT


async def test_the_start_of_a_lockout_is_a_security_event_with_the_address_as_typed(client):
    await fail_to_sign_in(client, "Nobody@example.com", 4)
    assert await security_events(client, type="lockout_started") == []

    await fail_to_sign_in(client, "Nobody@example.com", 3)

    # Once: the attempts made during the lockout start nothing.
    [started] = await security_events(client, type="lockout_started")
    assert (started["actor"], started["actor_email"], started["details"]) == (
        None,
        "Nobody@example.com",
        {"failed_sign_ins": 5, "locked_until": "2026-11-17T09:45:00+00:00"},
    )
    refused = await security_events(client, type="sign_in_failed", outcome="refused")
    assert [event["details"]["reason"] for event in refused] == ["locked_out", "locked_out"]


async def test_the_lockout_of_a_users_address_names_the_user_and_when_it_ends(client, clock):
    await add_user(client, "nina@example.com")
    clock.pass_(minutes=5)

    await fail_to_sign_in(client, "Nina@example.com", 5)

    [started] = await security_events(client, type="lockout_started")
    assert (started["actor"]["email"], started["object_type"], started["details"]) == (
        "nina@example.com",
        "user",
        {"failed_sign_ins": 5, "locked_until": "2026-11-17T09:50:00+00:00"},
    )


async def test_recording_a_failed_sign_in_removes_the_records_that_no_longer_matter(client, sessions, clock):
    async def addresses_on_record() -> list[str]:
        async with sessions() as session:
            return sorted(await session.scalars(select(FailedSignIns.email)))

    await fail_to_sign_in(client, "once@example.com", 1)
    clock.pass_(minutes=10)
    await fail_to_sign_in(client, "locked-out@example.com", 5)
    clock.pass_(minutes=10)

    # The window of the first is over; the lockout of the second is not.
    await fail_to_sign_in(client, "recent@example.com", 1)
    assert await addresses_on_record() == ["locked-out@example.com", "recent@example.com"]

    clock.pass_(minutes=5)
    await fail_to_sign_in(client, "latest@example.com", 1)
    assert await addresses_on_record() == ["latest@example.com", "recent@example.com"]


async def test_an_address_too_long_to_be_a_users_is_answered_as_a_failed_sign_in(client):
    assert (await sign_in_from_elsewhere(client, "a" * 400 + "@example.com")).status_code == 401
