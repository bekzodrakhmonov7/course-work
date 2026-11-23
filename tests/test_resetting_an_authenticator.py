"""A system administrator resets another user's authenticator, and sees in the list of users who has one.

Over the HTTP API, as tests/test_two_step_sign_in.py, whose helpers these tests use.
"""

from uuid import uuid4

from tests.api import WikiClient, add_system_administrator, add_user, auth_header, security_events, session_token_in, signed_in
from tests.test_recovery_codes import add_user_with_recovery_codes
from tests.test_remembered_browsers import sign_in as sign_in_from_browser
from tests.test_two_step_sign_in import CODE_NEEDED, WRONG_CODE, begin_set_up, code_of, complete_set_up, sign_in
from tests.test_two_step_sign_in_requirement import (
    SET_UP_DUE,
    add_system_administrator_with_authenticator,
    me,
    require_of_everyone,
)


async def reset(client: WikiClient, header: dict, user_id: str):
    return await client.post(f"/users/{user_id}/authenticator/reset", headers=header)


async def id_of(client: WikiClient, header: dict) -> str:
    return (await me(client, header))["id"]


async def test_after_a_reset_the_password_alone_signs_in_and_the_open_session_keeps_working(client):
    root = await signed_in(client, await add_system_administrator(client, "root@example.com"))
    nina, _, _ = await add_user_with_recovery_codes(client, "nina@example.com")

    response = await reset(client, root, await id_of(client, nina))

    assert response.status_code == 204, response.text
    assert (await me(client, nina))["has_authenticator"] is False
    assert (await sign_in(client, "nina@example.com")).status_code == 200


async def test_after_a_reset_the_old_codes_recovery_codes_and_remembered_browser_token_all_fail(client):
    root = await signed_in(client, await add_system_administrator(client, "root@example.com"))
    nina, old_secret, old_codes = await add_user_with_recovery_codes(client, "nina@example.com")
    token = (
        await sign_in_from_browser(client, "nina@example.com", code=code_of(client, old_secret), remember=True)
    ).json()["remembered_browser_token"]
    client.clock.pass_(seconds=30)

    assert (await reset(client, root, await id_of(client, nina))).status_code == 204

    # The password alone signs in; the question is what the old ones are worth once an authenticator is set up again.
    new_secret = (await begin_set_up(client, nina)).json()["secret"]
    assert (await complete_set_up(client, nina, code_of(client, new_secret))).status_code == 200
    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com", code=code_of(client, old_secret))).json() == WRONG_CODE
    assert (await sign_in(client, "nina@example.com", code=old_codes[0])).json() == WRONG_CODE
    assert (await sign_in_from_browser(client, "nina@example.com", browser=token)).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", code=code_of(client, new_secret))).status_code == 200


async def test_while_two_step_sign_in_is_required_a_reset_takes_the_user_to_set_up_at_the_next_sign_in(client):
    nina, _, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    root = await require_of_everyone(client)

    assert (await reset(client, root, await id_of(client, nina))).status_code == 204

    # The session that was open is an ordinary one until it ends.
    assert (await client.get("/hubs", headers=nina)).status_code == 200
    response = await sign_in(client, "nina@example.com")
    assert response.status_code == 200, response.text
    session = auth_header(session_token_in(response))
    assert (await client.get("/hubs", headers=session)).json() == SET_UP_DUE
    assert (await me(client, session))["set_up_due"] is True


async def test_only_a_system_administrator_resets_and_not_their_own(client):
    nina, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    omar, _, _ = await add_user_with_recovery_codes(client, "omar@example.com")
    root, root_secret = await add_system_administrator_with_authenticator(client, "root@example.com")
    ninas_id = await id_of(client, nina)

    assert (await client.post(f"/users/{ninas_id}/authenticator/reset")).status_code == 401
    assert (await reset(client, omar, ninas_id)).status_code == 403
    assert (await reset(client, nina, ninas_id)).status_code == 403
    assert (await reset(client, root, str(uuid4()))).status_code == 404
    own = await reset(client, root, await id_of(client, root))
    assert own.status_code == 400, own.text
    assert own.json() == {"detail": "System administrators cannot reset their own authenticator"}

    # Nothing was reset on the way.
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200
    assert (await sign_in(client, "root@example.com", code=code_of(client, root_secret))).status_code == 200


async def test_resetting_a_user_without_an_authenticator_changes_nothing_and_says_so(client, mailer):
    root = await signed_in(client, await add_system_administrator(client, "root@example.com"))
    omar = await signed_in(client, await add_user(client, "omar@example.com"))
    # A set-up that is pending is not an authenticator, and a reset leaves it pending.
    secret = (await begin_set_up(client, omar)).json()["secret"]

    response = await reset(client, root, await id_of(client, omar))

    assert response.status_code == 409, response.text
    assert response.json() == {"detail": "This user has no authenticator set up.", "code": "no_authenticator"}
    assert mailer.sent == []
    assert await security_events(client, type="authenticator_reset") == []
    assert (await complete_set_up(client, omar, code_of(client, secret))).status_code == 200


async def test_the_user_is_emailed_that_a_system_administrator_reset_their_authenticator_and_it_is_recorded(
    client, mailer
):
    root = await signed_in(client, await add_system_administrator(client, "root@example.com"))
    nina, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    mailer.sent.clear()

    await reset(client, root, await id_of(client, nina))

    [email] = mailer.sent
    assert email.to == "nina@example.com"
    assert email.subject == "A system administrator reset the authenticator of your account at Course Work Wiki"
    assert "The authenticator and the recovery codes you had no longer work." in email.text
    assert "If this was not you, tell a system administrator." in email.text
    assert "If this was not you, tell a system administrator." in email.html
    assert secret not in email.text + email.html
    [reset_event] = await security_events(client, type="authenticator_reset")
    assert (reset_event["actor"]["email"], reset_event["object_id"], reset_event["details"]) == (
        "root@example.com",
        await id_of(client, nina),
        {},
    )


async def test_the_list_of_users_says_who_has_an_authenticator_and_a_pending_set_up_does_not_count(client):
    root = await signed_in(client, await add_system_administrator(client, "root@example.com"))
    nina, _, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    omar = await signed_in(client, await add_user(client, "omar@example.com"))
    await begin_set_up(client, omar)

    async def listed() -> dict:
        return {user["email"]: user for user in (await client.get("/users", headers=root)).json()}

    assert {email: user["has_authenticator"] for email, user in (await listed()).items()} == {
        "root@example.com": False,
        "nina@example.com": True,
        "omar@example.com": False,
    }
    # Nothing else about a user's two-step sign-in is shown.
    assert not [fact for fact in (await listed())["nina@example.com"] if "recovery" in fact or "browser" in fact]

    await reset(client, root, await id_of(client, nina))

    assert (await listed())["nina@example.com"]["has_authenticator"] is False
