"""A user who forgot their password resets it by email, over the HTTP API with a recording mailer and a clock the test moves."""

import asyncio
import hashlib

import pytest
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy import select

from course_work.models import PasswordReset, User
from tests.api import PASSWORD as OLD_PASSWORD
from tests.api import add_user, auth_header, session_token_in, sign_in_from_elsewhere, token_in
from tests.api import fail_to_sign_in as fail
from course_work.services.lockouts import Lockouts
from course_work.services.password_resets import PasswordResets
from tests.fakes import Clock, Deferred, RecordingMailer

NEW_PASSWORD = "a-newly-chosen-password"

# What every refused link is answered with, whatever made it unusable.
NOT_VALID = {"detail": "This reset link is no longer valid. Ask for a new one", "code": "reset_link_not_valid"}


async def ask(client: AsyncClient, email: str):
    return await client.post("/auth/password-reset", json={"email": email})


async def asked(client: AsyncClient, mailer: RecordingMailer, email: str) -> str:
    """Ask for a reset link for `email` and return the token of the link the email carries."""
    before = len(mailer.sent)
    assert (await ask(client, email)).status_code == 204
    assert len(mailer.sent) == before + 1
    return token_in(mailer.sent[-1])


async def reset(client: AsyncClient, token: str, password: str = NEW_PASSWORD):
    return await client.post("/auth/password-reset/confirm", json={"token": token, "password": password})


async def sign_in(client: AsyncClient, email: str, password: str):
    return await client.post("/auth/token", data={"username": email, "password": password})


async def test_an_active_user_is_emailed_a_link_on_the_wikis_public_address_that_says_when_it_expires(
    client, sessions, mailer
):
    await add_user(client, "nina@example.com")

    response = await ask(client, "Nina@Example.com")

    assert response.status_code == 204
    assert response.content == b""
    [email] = mailer.sent
    assert email.to == "nina@example.com"
    assert "https://wiki.example.test/reset-password?token=" in email.text
    assert "https://wiki.example.test/reset-password?token=" in email.html
    # The clock stands at 17 November 2026, 09:30 UTC; a reset link lives one hour.
    assert "17 November 2026, 10:30 UTC" in email.text
    assert "17 November 2026, 10:30 UTC" in email.html


async def test_the_answer_is_the_same_for_an_active_users_a_deactivated_users_and_an_unknown_address(
    client, sessions, mailer
):
    await add_user(client, "active@example.com")
    await add_user(client, "deactivated@example.com", is_active=False)

    answers = [
        await ask(client, address)
        for address in ("active@example.com", "deactivated@example.com", "nobody@example.com")
    ]

    assert [answer.status_code for answer in answers] == [204, 204, 204]
    assert [answer.content for answer in answers] == [b"", b"", b""]
    # Only the active user was sent anything.
    assert [email.to for email in mailer.sent] == ["active@example.com"]


async def test_the_answer_does_not_depend_on_the_email_being_sent(client, sessions, mailer):
    await add_user(client, "nina@example.com")
    mailer.fail = True

    response = await ask(client, "nina@example.com")

    assert response.status_code == 204
    assert response.content == b""


@pytest.mark.parametrize("address", ["active@example.com", "deactivated@example.com", "nobody@example.com"])
async def test_every_address_is_answered_before_anything_is_stored_or_sent(client, sessions, address):
    await add_user(client, "active@example.com")
    await add_user(client, "deactivated@example.com", is_active=False)
    mailer, after_the_answer = RecordingMailer(), Deferred()

    async with sessions() as session:
        built_on = dict(
            mailer=mailer,
            public_url="https://wiki.example.test",
            wiki_name="Wiki",
            now=Clock(),
            defer=after_the_answer,
        )
        password_resets = PasswordResets(session, lockouts=Lockouts(session, **built_on), **built_on)
        await password_resets.request(email=address)

        # Whatever the address, the caller is answered with the same work left to do.
        assert after_the_answer.pending == 1
        assert mailer.sent == []
        assert (await session.scalars(select(PasswordReset))).all() == []

        await after_the_answer.run()

    assert [email.to for email in mailer.sent] == (["active@example.com"] if address.startswith("active") else [])
    async with sessions() as session:
        assert len((await session.scalars(select(PasswordReset))).all()) == len(mailer.sent)


async def test_using_the_link_sets_the_new_password_and_gives_no_session(client, sessions, mailer):
    await add_user(client, "nina@example.com")
    token = await asked(client, mailer, "nina@example.com")

    response = await reset(client, token)

    assert response.status_code == 204, response.text
    assert response.content == b""
    assert (await sign_in(client, "nina@example.com", NEW_PASSWORD)).status_code == 200
    assert (await sign_in(client, "nina@example.com", OLD_PASSWORD)).status_code == 401


async def test_every_session_opened_before_the_reset_ends_and_the_new_password_opens_a_new_one(client, sessions, mailer):
    """A reset is a sign that something leaked: whoever signed in with the old password is signed out everywhere."""
    await add_user(client, "nina@example.com")
    opened = [auth_header(session_token_in(await sign_in(client, "nina@example.com", OLD_PASSWORD))) for _ in range(2)]

    assert (await reset(client, await asked(client, mailer, "nina@example.com"))).status_code == 204

    assert [(await client.get("/auth/me", headers=session)).status_code for session in opened] == [401, 401]
    again = auth_header(session_token_in(await sign_in(client, "nina@example.com", NEW_PASSWORD)))
    assert (await client.get("/auth/me", headers=again)).json()["email"] == "nina@example.com"


async def test_a_link_works_once(client, sessions, mailer):
    await add_user(client, "nina@example.com")
    token = await asked(client, mailer, "nina@example.com")
    assert (await reset(client, token)).status_code == 204

    again = await reset(client, token, "another-long-password")

    assert again.status_code == 410
    assert again.json() == NOT_VALID
    assert (await sign_in(client, "nina@example.com", "another-long-password")).status_code == 401
    assert (await sign_in(client, "nina@example.com", NEW_PASSWORD)).status_code == 200


async def test_a_link_works_for_one_hour_and_no_longer(client, sessions, mailer, clock):
    await add_user(client, "early@example.com")
    await add_user(client, "late@example.com")
    in_time = await asked(client, mailer, "early@example.com")
    too_late = await asked(client, mailer, "late@example.com")

    clock.pass_(minutes=59)
    assert (await reset(client, in_time)).status_code == 204
    clock.pass_(minutes=1)
    refused = await reset(client, too_late)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    assert (await sign_in(client, "late@example.com", OLD_PASSWORD)).status_code == 200


async def test_asking_again_makes_the_earlier_link_invalid(client, sessions, mailer, clock):
    await add_user(client, "nina@example.com")
    first = await asked(client, mailer, "nina@example.com")
    clock.pass_(minutes=1)
    second = await asked(client, mailer, "nina@example.com")

    refused = await reset(client, first)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    assert (await reset(client, second)).status_code == 204


async def test_asking_again_within_a_minute_sends_nothing_and_the_link_already_sent_still_works(
    client, sessions, mailer, clock
):
    # Otherwise whoever knows an address could void each link before its owner opens it.
    await add_user(client, "nina@example.com")
    first = await asked(client, mailer, "nina@example.com")
    clock.pass_(seconds=59)

    again = await ask(client, "nina@example.com")

    assert again.status_code == 204
    assert again.content == b""
    assert len(mailer.sent) == 1
    assert (await reset(client, first)).status_code == 204


async def test_of_many_requests_sent_at_the_same_moment_one_emails_a_link_and_that_link_works(client, sessions, mailer):
    await add_user(client, "nina@example.com")

    answers = await asyncio.gather(*(ask(client, "nina@example.com") for _ in range(5)))

    assert [answer.status_code for answer in answers] == [204] * 5
    [email] = mailer.sent
    assert (await reset(client, token_in(email))).status_code == 204


async def test_an_unknown_a_used_and_an_expired_link_get_the_same_answer(client, sessions, mailer, clock):
    await add_user(client, "used@example.com")
    await add_user(client, "expired@example.com")
    used = await asked(client, mailer, "used@example.com")
    await reset(client, used)
    expired = await asked(client, mailer, "expired@example.com")
    clock.pass_(hours=2)

    answers = [await reset(client, token) for token in ("no-such-token", used, expired)]

    assert [answer.status_code for answer in answers] == [410, 410, 410]
    assert [answer.json() for answer in answers] == [NOT_VALID, NOT_VALID, NOT_VALID]
    assert len({answer.content for answer in answers}) == 1


# The user is nina.novak@example.com, named Nina Novak.
@pytest.mark.parametrize(
    ("password", "requirement", "sentence"),
    [
        ("short-one", "too_short", "The password must be at least 12 characters long"),
        ("p" * 129, "too_long", "The password must be at most 128 characters long"),
        ("password1234", "unsafe", "The password is on the list of unsafe passwords"),
        ("a-NINA.novak-secret", "contains_email", "The password must not contain your email address"),
        ("the-quiet-NOVAK-secret", "contains_name", "The password must not contain your name"),
    ],
)
async def test_a_password_the_rule_refuses_is_refused_with_the_reason_and_the_link_still_works(
    client, sessions, mailer, password, requirement, sentence
):
    await add_user(client, "nina@example.com", full_name="Nina Novak")
    token = await asked(client, mailer, "nina@example.com")

    refused = await reset(client, token, password)

    assert refused.status_code == 422
    assert refused.json() == {"detail": sentence, "code": "password_refused", "requirement": requirement}
    assert (await sign_in(client, "nina@example.com", OLD_PASSWORD)).status_code == 200
    assert (await reset(client, token)).status_code == 204


async def test_a_user_deactivated_after_the_email_was_sent_cannot_use_the_link(client, sessions, mailer):
    user = await add_user(client, "nina@example.com")
    token = await asked(client, mailer, "nina@example.com")
    async with sessions() as session:
        (await session.get(User, UUID(user["id"]))).is_active = False
        await session.commit()

    refused = await reset(client, token)

    assert refused.status_code == 410
    assert refused.json() == NOT_VALID
    # The password is as it was: reactivated, the user signs in with the old one.
    async with sessions() as session:
        (await session.get(User, UUID(user["id"]))).is_active = True
        await session.commit()
    assert (await sign_in(client, "nina@example.com", NEW_PASSWORD)).status_code == 401
    assert (await sign_in(client, "nina@example.com", OLD_PASSWORD)).status_code == 200


async def test_a_reset_during_a_lockout_ends_the_lockout_with_its_count_and_gives_no_session(
    client, sessions, mailer
):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    assert (await sign_in_from_elsewhere(client, "nina@example.com", OLD_PASSWORD)).status_code == 429

    # A lockout does not stand in the way of asking: the email goes out as on any other day.
    token = await asked(client, mailer, "Nina@Example.com")
    response = await reset(client, token)

    assert response.status_code == 204
    assert response.content == b""
    # No clock moved: the 15 minutes are not over. The count starts from nothing.
    assert (await sign_in_from_elsewhere(client, "nina@example.com", NEW_PASSWORD)).status_code == 200
    assert await fail(client, "nina@example.com", 4) == [401, 401, 401, 401]
    assert (await sign_in_from_elsewhere(client, "nina@example.com", NEW_PASSWORD)).status_code == 200


async def test_a_reset_the_password_rule_refuses_leaves_the_lockout_as_it_was(client, sessions, mailer, clock):
    await add_user(client, "nina@example.com")
    await fail(client, "nina@example.com", 5)
    token = await asked(client, mailer, "nina@example.com")

    assert (await reset(client, token, "short-one")).status_code == 422

    assert (await sign_in_from_elsewhere(client, "nina@example.com", OLD_PASSWORD)).status_code == 429
    # It ends when it would have: 15 minutes after it began.
    clock.pass_(minutes=14, seconds=59)
    assert (await sign_in_from_elsewhere(client, "nina@example.com", OLD_PASSWORD)).status_code == 429
    clock.pass_(seconds=1)
    assert (await sign_in_from_elsewhere(client, "nina@example.com", OLD_PASSWORD)).status_code == 200


async def test_asking_for_a_reset_is_rate_limited_like_sign_in(client):
    answers = [(await ask(client, "nobody@example.com")).status_code for _ in range(6)]

    assert answers == [204, 204, 204, 204, 204, 429]


async def test_using_a_link_is_rate_limited_like_sign_in(client):
    answers = [(await reset(client, "no-such-token")).status_code for _ in range(6)]

    assert answers == [410, 410, 410, 410, 410, 429]


async def test_only_a_hash_of_the_token_is_stored(client, sessions, mailer):
    await add_user(client, "nina@example.com")
    token = await asked(client, mailer, "nina@example.com")

    async with sessions() as session:
        [stored] = (await session.scalars(select(PasswordReset))).all()

    assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()
