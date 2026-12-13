"""How long an emailed link works: one lifetime for invitation links and one for reset links, for the whole wiki, set by
a system administrator; 72 hours and one hour until set. A link is given its expiry when it is sent, so a change holds
for links sent after it.

Over the HTTP API with a recording mailer and a clock the test moves.
"""

import pytest

from tests.api import add_first_system_administrator, add_user, auth_header, login, security_events, time_passes, token_in
from tests.password_reset import ask_for_reset_link, reset_password

LIFETIMES = "/admin/link-lifetimes"


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


async def _set(client, headers, invitation_hours, reset_link_hours):
    return await client.put(
        LIFETIMES, json={"invitation_hours": invitation_hours, "reset_link_hours": reset_link_hours}, headers=headers
    )


async def test_the_lifetimes_are_72_hours_and_one_hour_until_set_and_only_a_system_administrator_reads_and_sets_them(
    client,
):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))

    assert (await client.get(LIFETIMES, headers=root)).json() == {"invitation_hours": 72, "reset_link_hours": 1}
    assert (await client.get(LIFETIMES, headers=boris)).status_code == 403
    assert (await _set(client, boris, 24, 2)).status_code == 403
    assert (await client.put(LIFETIMES, json={"invitation_hours": 24, "reset_link_hours": 2})).status_code == 401

    changed = await _set(client, root, 24, 2)

    assert (changed.status_code, changed.json()) == (200, {"invitation_hours": 24, "reset_link_hours": 2})
    assert (await client.get(LIFETIMES, headers=root)).json() == {"invitation_hours": 24, "reset_link_hours": 2}


@pytest.mark.parametrize(
    "invitation_hours, reset_link_hours",
    [(0, 1), (721, 1), (72, 0), (72, 25), (None, 1), (72, None), (1.5, 1), ("72", 1)],
)
async def test_an_invitation_lifetime_outside_1_to_720_hours_or_a_reset_one_outside_1_to_24_is_refused(
    client, invitation_hours, reset_link_hours
):
    root = await _root(client)

    assert (await _set(client, root, invitation_hours, reset_link_hours)).status_code == 422
    assert (await client.get(LIFETIMES, headers=root)).json() == {"invitation_hours": 72, "reset_link_hours": 1}


async def test_setting_the_lifetimes_is_a_security_event_naming_the_old_and_new_value_of_each_changed(client):
    root = await _root(client)

    await _set(client, root, 48, 3)
    await _set(client, root, 48, 4)

    second, first = await security_events(client, type="link_lifetimes_set")
    assert (first["actor"]["email"], first["details"]) == (
        "root@example.com",
        {"invitation_hours_before": 72, "invitation_hours_after": 48, "reset_link_hours_before": 1, "reset_link_hours_after": 3},
    )
    assert second["details"] == {"reset_link_hours_before": 3, "reset_link_hours_after": 4}


async def test_an_invitation_sent_or_sent_again_after_a_change_expires_by_the_new_lifetime(client, mailer, clock):
    root = await _root(client)
    before = (await client.post("/invitations", json={"email": "before@example.com"}, headers=root)).json()

    await _set(client, root, 24, 1)
    after = (await client.post("/invitations", json={"email": "after@example.com"}, headers=root)).json()

    # The clock stands at 17 November 2026, 09:30 UTC.
    assert before["expires_at"].startswith("2026-11-20T09:30")
    assert after["expires_at"].startswith("2026-11-18T09:30")
    assert "18 November 2026, 09:30 UTC" in mailer.sent[-1].text

    await time_passes(client, hours=1)
    resent = (await client.post(f"/invitations/{before['id']}/resend", headers=root)).json()
    assert resent["expires_at"].startswith("2026-11-18T10:30")


async def test_a_reset_link_sent_after_a_change_works_for_the_new_lifetime_and_one_sent_before_keeps_its_own(
    client, mailer, clock
):
    root = await _root(client)
    await add_user(client, "early@example.com")
    await add_user(client, "late@example.com")
    sent_before = await ask_for_reset_link(client, mailer, "early@example.com")

    await _set(client, root, 72, 3)
    sent_after = await ask_for_reset_link(client, mailer, "late@example.com")
    assert "17 November 2026, 12:30 UTC" in mailer.sent[-1].text

    clock.pass_(hours=1)
    assert (await reset_password(client, sent_before)).status_code == 410
    clock.pass_(hours=1, minutes=59)
    assert (await reset_password(client, sent_after)).status_code == 204


async def test_a_shorter_lifetime_does_not_keep_a_user_from_asking_again_a_minute_after_their_last_link(
    client, mailer, clock
):
    root = await _root(client)
    await add_user(client, "nina@example.com")
    await _set(client, root, 72, 24)
    first = await ask_for_reset_link(client, mailer, "nina@example.com")
    await _set(client, root, 72, 1)
    clock.pass_(minutes=1)

    second = await ask_for_reset_link(client, mailer, "nina@example.com")

    assert (await reset_password(client, first)).status_code == 410
    assert (await reset_password(client, second)).status_code == 204
    assert token_in(mailer.sent[-1]) == second
