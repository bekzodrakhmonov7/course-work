"""A person whose address is locked out asks for an unlock link by email.

Over the HTTP API, with a recording mailer and a clock the test moves. The
clock stands at 17 November 2026, 09:30 UTC, so a lockout started at once
ends at 09:45.
"""

import hashlib
from itertools import count

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from course_work.config import get_settings
from course_work.models import UnlockLink
from course_work.services.lockouts import Lockouts
from tests.api import WikiClient, add_user, token_in
from tests.fakes import Clock, Deferred, RecordingMailer
from tests.test_lockout import fail

_client_addresses = count(1)


async def ask(client: WikiClient, email: str):
    """Ask for an unlock link from a client address nobody asked from before."""
    transport = ASGITransport(app=client.app, client=(f"10.1.{next(_client_addresses)}.1", 50000))
    async with AsyncClient(transport=transport, base_url="http://test") as someone:
        return await someone.post("/auth/unlock-link", json={"email": email})


async def stored_links(client: WikiClient) -> list[UnlockLink]:
    async with client.sessions() as session:
        return list(await session.scalars(select(UnlockLink)))


async def test_an_active_user_whose_address_is_locked_out_is_emailed_a_link_that_says_when_it_stops_working(
    client, mailer
):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)

    response = await ask(client, "Nina@Example.com")

    assert response.status_code == 204
    assert response.content == b""
    [email] = mailer.sent
    assert email.to == "nina@example.com"
    for version in (email.text, email.html):
        assert "https://wiki.example.test/unlock?token=" in version
        # The end of the lockout.
        assert "17 November 2026, 09:45 UTC" in version
        assert get_settings().app_name in version
        assert "failed sign-in attempts for this address" in version
        assert "set a new password" in version


async def test_the_answer_is_the_same_whatever_the_address_and_only_the_active_locked_out_user_is_emailed(
    client, mailer
):
    await add_user(client, "locked-out@example.com")
    await add_user(client, "open@example.com")
    await add_user(client, "deactivated@example.com", is_active=False)
    for address in ("locked-out@example.com", "deactivated@example.com", "nobody@example.com"):
        await fail(client, address, 5)
    await fail(client, "open@example.com", 4)

    answers = [
        await ask(client, address)
        for address in ("locked-out@example.com", "open@example.com", "deactivated@example.com", "nobody@example.com")
    ]

    assert [answer.status_code for answer in answers] == [204, 204, 204, 204]
    assert [answer.content for answer in answers] == [b"", b"", b"", b""]
    assert [email.to for email in mailer.sent] == ["locked-out@example.com"]
    # Nothing is stored for the others.
    assert len(await stored_links(client)) == 1


async def test_a_user_is_emailed_at_most_one_link_a_minute_and_three_in_a_lockout(client, mailer, clock):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    await ask(client, "nina@example.com")
    first = token_in(mailer.sent[0])

    # Within the minute nothing is sent, and the link already sent stays the one that works.
    clock.pass_(seconds=59)
    assert (await ask(client, "nina@example.com")).status_code == 204
    assert len(mailer.sent) == 1
    [stored] = await stored_links(client)
    assert stored.token_hash == hashlib.sha256(first.encode()).hexdigest()

    # After it a new link is sent, and it is the only one kept.
    clock.pass_(seconds=1)
    await ask(client, "nina@example.com")
    assert len(mailer.sent) == 2
    second = token_in(mailer.sent[1])
    assert second != first
    [stored] = await stored_links(client)
    assert stored.token_hash == hashlib.sha256(second.encode()).hexdigest()

    clock.pass_(minutes=1)
    await ask(client, "nina@example.com")
    assert len(mailer.sent) == 3

    # The fourth request of the lockout, however late.
    clock.pass_(minutes=5)
    fourth = await ask(client, "nina@example.com")
    assert fourth.status_code == 204
    assert fourth.content == b""
    assert len(mailer.sent) == 3


async def test_a_new_lockout_of_the_same_address_allows_three_emails_again(client, mailer, clock):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    for _ in range(4):
        await ask(client, "nina@example.com")
        clock.pass_(minutes=1)
    assert len(mailer.sent) == 3

    # The first lockout ends at 09:45; the next starts then.
    clock.pass_(minutes=11)
    await fail(client, "nina@example.com", 5)
    for _ in range(4):
        await ask(client, "nina@example.com")
        clock.pass_(minutes=1)

    assert len(mailer.sent) == 6
    assert "17 November 2026, 10:00 UTC" in mailer.sent[-1].text


async def test_the_answer_does_not_depend_on_the_email_being_sent(client, mailer):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    mailer.fail = True

    response = await ask(client, "nina@example.com")

    assert response.status_code == 204
    assert response.content == b""


async def test_the_caller_is_answered_before_anything_is_stored_or_sent(client, sessions):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    mailer, after_the_answer = RecordingMailer(), Deferred()

    async with sessions() as session:
        lockouts = Lockouts(
            session,
            mailer=mailer,
            public_url="https://wiki.example.test",
            wiki_name="Wiki",
            now=Clock(),
            defer=after_the_answer,
        )
        await lockouts.request_unlock_link("nina@example.com")

        assert after_the_answer.pending == 1
        assert mailer.sent == []
        assert await stored_links(client) == []

        await after_the_answer.run()

    assert [email.to for email in mailer.sent] == ["nina@example.com"]
    assert len(await stored_links(client)) == 1


async def test_only_a_hash_of_the_token_is_stored(client, mailer):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    await ask(client, "nina@example.com")

    [stored] = await stored_links(client)

    assert stored.token_hash == hashlib.sha256(token_in(mailer.sent[0]).encode()).hexdigest()


async def test_an_address_that_is_not_an_email_address_is_answered_as_any_other(client, mailer):
    # The sign-in form sends whatever was typed, and sign-in closes for that too.
    await fail(client, "not an address", 5)

    response = await ask(client, "not an address")

    assert response.status_code == 204
    assert response.content == b""
    assert mailer.sent == []


async def test_asking_is_limited_to_five_requests_a_minute_from_one_client_address(client):
    answers = [
        (await client.post("/auth/unlock-link", json={"email": "nobody@example.com"})).status_code for _ in range(6)
    ]

    assert answers == [204, 204, 204, 204, 204, 429]


async def test_a_password_reset_that_ends_the_lockout_leaves_no_unlock_link_behind(client, mailer):
    # Otherwise the link could end a lockout that starts before it expires, one it does not belong to.
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    await ask(client, "nina@example.com")
    await client.post("/auth/password-reset", json={"email": "nina@example.com"})
    reset = await client.post(
        "/auth/password-reset/confirm",
        json={"token": token_in(mailer.sent[-1]), "password": "a-newly-chosen-password"},
    )
    assert reset.status_code == 200, reset.text

    assert await stored_links(client) == []


async def test_recording_a_failed_sign_in_removes_the_unlock_links_past_their_expiry(client, clock):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    await ask(client, "nina@example.com")

    clock.pass_(minutes=14, seconds=59)
    await fail(client, "someone-else@example.com", 1)
    assert len(await stored_links(client)) == 1

    clock.pass_(seconds=1)
    await fail(client, "someone-else@example.com", 1)
    assert await stored_links(client) == []
