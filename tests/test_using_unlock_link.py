"""A person opens the unlock link they were emailed, and the lockout of their address ends.

Over the HTTP API, with a recording mailer and a clock the test moves. The
clock stands at 17 November 2026, 09:30 UTC, so a lockout started at once
ends at 09:45.
"""

import asyncio
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select, text

from course_work.models import UnlockLink, User
from course_work.services.email_links import active_user_to_email, store_link
from tests.api import LOCKED_OUT, PASSWORD, WikiClient, add_user, from_elsewhere, security_events, signed_in, token_in
from tests.api import ask_for_unlock_link
from tests.api import fail_to_sign_in
from tests.api import sign_in_from_elsewhere

NOT_VALID = {"detail": "This link is no longer valid.", "code": "unlock_link_not_valid"}

async def use(client: WikiClient, token: str, **kwargs):
    """Use an unlock link from a client address nobody used one from before."""
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/unlock", json={"token": token}, **kwargs)


async def locked_out_with_a_link(client: WikiClient, email: str = "nina@example.com") -> str:
    """Lock the address out, ask for an unlock link, and return the token of the link the email carries."""
    await fail_to_sign_in(client, email, 5)
    await ask_for_unlock_link(client, email)
    return token_in(client.mailer.sent[-1])


async def test_after_the_link_is_used_the_right_password_signs_in_at_once(client):
    await add_user(client, "nina@example.com")
    token = await locked_out_with_a_link(client)
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 429

    response = await use(client, token)

    # No session: the link does not sign anyone in.
    assert response.status_code == 204
    assert response.content == b""
    assert "set-cookie" not in response.headers
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_using_the_link_does_not_change_the_password(client):
    await add_user(client, "nina@example.com")

    await use(client, await locked_out_with_a_link(client))

    assert (await sign_in_from_elsewhere(client, "nina@example.com")).status_code == 401


async def test_after_the_link_is_used_the_count_starts_from_nothing(client):
    await add_user(client, "nina@example.com")
    await use(client, await locked_out_with_a_link(client))

    assert await fail_to_sign_in(client, "nina@example.com", 4) == [401, 401, 401, 401]

    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_the_link_is_refused_a_second_time(client):
    await add_user(client, "nina@example.com")
    token = await locked_out_with_a_link(client)
    assert (await use(client, token)).status_code == 204
    # A lockout the link does not belong to, started before the link would have expired.
    await fail_to_sign_in(client, "nina@example.com", 5)

    again = await use(client, token)

    assert again.status_code == 410
    assert again.json() == NOT_VALID
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).json() == LOCKED_OUT


async def test_the_link_works_until_the_end_of_its_lockout_and_no_longer(client, clock):
    await add_user(client, "nina@example.com")
    await add_user(client, "omar@example.com")
    in_time = await locked_out_with_a_link(client, "nina@example.com")
    too_late = await locked_out_with_a_link(client, "omar@example.com")

    clock.pass_(minutes=14, seconds=59)
    assert (await use(client, in_time)).status_code == 204
    clock.pass_(seconds=1)
    refused = await use(client, too_late)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID


async def test_the_link_of_an_earlier_email_is_refused_once_a_newer_email_was_sent(client, mailer, clock):
    await add_user(client, "nina@example.com")
    first = await locked_out_with_a_link(client)
    clock.pass_(minutes=1)
    await ask_for_unlock_link(client, "nina@example.com")
    second = token_in(mailer.sent[-1])
    assert second != first

    refused = await use(client, first)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 429
    assert (await use(client, second)).status_code == 204
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_asking_again_within_a_minute_sends_nothing_and_the_link_already_sent_still_works(client, mailer, clock):
    await add_user(client, "nina@example.com")
    token = await locked_out_with_a_link(client)
    clock.pass_(seconds=59)

    await ask_for_unlock_link(client, "nina@example.com")

    assert len(mailer.sent) == 1
    assert (await use(client, token)).status_code == 204
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_a_user_deactivated_after_the_email_was_sent_cannot_use_the_link(client, sessions):
    user = await add_user(client, "nina@example.com")
    token = await locked_out_with_a_link(client)
    async with sessions() as session:
        (await session.get(User, UUID(user["id"]))).is_active = False
        await session.commit()

    refused = await use(client, token)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    # The lockout is as it was.
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).json() == LOCKED_OUT


async def test_a_link_used_while_a_new_one_is_being_emailed_waits_for_it_and_is_then_refused(client, sessions, clock):
    # Both hold the user's row before the link's, so neither waits for the other and nobody is answered with an error.
    await add_user(client, "nina@example.com")
    token = await locked_out_with_a_link(client)
    clock.pass_(minutes=1)

    async with sessions() as emailing:
        user = await active_user_to_email(emailing, "nina@example.com")
        using = asyncio.create_task(use(client, token))
        # Wait until the use of the link waits for a lock; in the opposite order it would be holding the link by then.
        waiting = select(func.count()).select_from(text("pg_locks")).where(text("NOT granted"))
        async with sessions() as watching:
            while not await watching.scalar(waiting):
                await asyncio.sleep(0.01)
        new_token = await store_link(
            emailing,
            UnlockLink,
            user.id,
            sent_at=clock(),
            expires_at=clock() + timedelta(minutes=14),
            emails_in_lockout=2,
        )
        await emailing.commit()

    refused = await using
    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    assert (await use(client, new_token)).status_code == 204


async def test_an_unknown_a_used_a_replaced_and_an_expired_link_get_the_same_answer(client, mailer, clock):
    for address in ("used@example.com", "replaced@example.com", "expired@example.com"):
        await add_user(client, address)
    expired = await locked_out_with_a_link(client, "expired@example.com")
    clock.pass_(minutes=14)
    used = await locked_out_with_a_link(client, "used@example.com")
    await use(client, used)
    replaced = await locked_out_with_a_link(client, "replaced@example.com")
    clock.pass_(minutes=1)
    await ask_for_unlock_link(client, "replaced@example.com")

    answers = [await use(client, token) for token in ("no-such-token", used, replaced, expired)]

    assert [answer.status_code for answer in answers] == [410, 410, 410, 410]
    assert [answer.json() for answer in answers] == [NOT_VALID] * 4
    assert len({tuple(sorted(answer.headers.items())) for answer in answers}) == 1


async def test_using_a_link_is_rate_limited_like_sign_in(client):
    answers = [(await client.post("/auth/unlock", json={"token": "no-such-token"})).status_code for _ in range(6)]

    assert answers == [410, 410, 410, 410, 410, 429]


async def test_the_link_works_with_someone_signed_in_and_that_session_still_answers(client):
    await add_user(client, "nina@example.com")
    someone_else = await signed_in(client, await add_user(client, "omar@example.com"))
    token = await locked_out_with_a_link(client)

    response = await use(client, token, headers=someone_else)

    assert response.status_code == 204
    me = await client.get("/auth/me", headers=someone_else)
    assert me.status_code == 200
    assert me.json()["email"] == "omar@example.com"
    assert (await sign_in_from_elsewhere(client, "nina@example.com", PASSWORD)).status_code == 200


async def test_sending_and_using_an_unlock_link_are_security_events_of_its_user(client):
    nina = await add_user(client, "nina@example.com")
    token = await locked_out_with_a_link(client)

    await use(client, token)
    # A refused link unlocks nothing; it is a failure of nobody, the link being gone.
    await use(client, token)

    events = [event for event in await security_events(client) if event["type"].startswith("unlock_link")]
    assert [(event["type"], event["actor"] and event["actor"]["email"], event["object_id"], event["outcome"]) for event in events] == [
        ("unlock_link_used", None, None, "failure"),
        ("unlock_link_used", "nina@example.com", nina["id"], "success"),
        ("unlock_link_sent", "nina@example.com", nina["id"], "success"),
    ]
