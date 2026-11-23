"""A system administrator sets the two-step sign-in requirement: `required` of every user, or `optional`.

Over the HTTP API, as tests/test_two_step_sign_in.py, whose helpers these tests use.
"""

from tests.api import (
    PASSWORD,
    WikiClient,
    add_system_administrator,
    add_user,
    auth_header,
    from_elsewhere,
    security_events,
    session_cookie_in,
    session_token_in,
    signed_in,
)
from tests.test_accepting_invitations import accept, invited
from tests.test_moving_and_turning_off_an_authenticator import move, turn_off
from tests.test_recovery_codes import add_user_with_recovery_codes
from tests.test_two_step_sign_in import CODE_NEEDED, begin_set_up, code_of, complete_set_up, sign_in

SETTINGS = "/admin/two-step-sign-in"
SET_UP_DUE = {"detail": "Set up an authenticator to go on.", "code": "set_up_due"}


async def add_system_administrator_with_authenticator(client: WikiClient, email: str) -> tuple[dict, str]:
    """Store a system administrator and set up their authenticator: their session's header and the secret."""
    header = await signed_in(client, await add_system_administrator(client, email))
    secret = (await begin_set_up(client, header)).json()["secret"]
    assert (await complete_set_up(client, header, code_of(client, secret))).status_code == 200
    client.clock.pass_(seconds=30)
    return header, secret


async def set_requirement(client: WikiClient, header: dict, requirement: str):
    return await client.put(SETTINGS, json={"requirement": requirement}, headers=header)


async def require_of_everyone(client: WikiClient) -> dict:
    """Set the requirement to `required`; the header of the system administrator who did."""
    root, _ = await add_system_administrator_with_authenticator(client, "root@example.com")
    assert (await set_requirement(client, root, "required")).status_code == 200
    return root


async def _requirement_events(client: WikiClient) -> list[tuple[str, dict]]:
    """The security events of the requirement set, newest first: who set it, and to what."""
    return [
        (event["actor"]["email"], event["details"])
        for event in await security_events(client, type="two_step_sign_in_requirement_set")
    ]


async def me(client: WikiClient, header: dict) -> dict:
    return (await client.get("/auth/me", headers=header)).json()


# The setting


async def test_the_requirement_is_optional_on_a_fresh_database_and_only_a_system_administrator_reads_and_changes_it(
    client,
):
    root, _ = await add_system_administrator_with_authenticator(client, "root@example.com")
    nina = await signed_in(client, await add_user(client, "nina@example.com"))

    assert (await client.get(SETTINGS, headers=root)).json() == {"requirement": "optional", "remembered_browser_days": 7}
    assert (await client.get(SETTINGS, headers=nina)).status_code == 403
    assert (await set_requirement(client, nina, "required")).status_code == 403
    assert (await client.get(SETTINGS)).status_code == 401
    assert (await client.put(SETTINGS, json={"requirement": "required"})).status_code == 401
    assert (await set_requirement(client, root, "sometimes")).status_code == 422
    assert (await client.get(SETTINGS, headers=root)).json() == {"requirement": "optional", "remembered_browser_days": 7}


async def test_a_system_administrator_with_an_authenticator_sets_required_and_one_without_cannot(client):
    root, _ = await add_system_administrator_with_authenticator(client, "root@example.com")
    other = await signed_in(client, await add_system_administrator(client, "other@example.com"))

    refused = await set_requirement(client, other, "required")

    assert refused.status_code == 409, refused.text
    assert refused.json() == {
        "detail": "Set up your own authenticator before requiring two-step sign-in of everyone.",
        "code": "no_authenticator",
    }
    assert (await client.get(SETTINGS, headers=root)).json() == {"requirement": "optional", "remembered_browser_days": 7}

    changed = await set_requirement(client, root, "required")

    assert changed.status_code == 200, changed.text
    assert changed.json() == {"requirement": "required", "remembered_browser_days": 7}
    assert (await client.get(SETTINGS, headers=other)).json() == {"requirement": "required", "remembered_browser_days": 7}
    [recorded] = await _requirement_events(client)
    assert recorded == ("root@example.com", {"requirement": "required"})
    # Any system administrator may relax it, with or without an authenticator.
    assert (await set_requirement(client, other, "optional")).json() == {"requirement": "optional", "remembered_browser_days": 7}
    assert (await _requirement_events(client))[0] == ("other@example.com", {"requirement": "optional"})


# The set-up session


async def test_while_required_a_user_without_an_authenticator_gets_a_session_good_for_set_up_only(client):
    await require_of_everyone(client)
    await add_user(client, "nina@example.com")

    response = await sign_in(client, "nina@example.com")

    assert response.status_code == 200, response.text
    session = auth_header(session_token_in(response))
    for path in ("/hubs", "/users", SETTINGS):
        refused = await client.get(path, headers=session)
        assert refused.status_code == 403, refused.text
        assert refused.json() == SET_UP_DUE
    async with from_elsewhere(client) as someone:
        refused = await someone.post(
            "/auth/password", json={"current_password": PASSWORD, "new_password": "another-long-password"}, headers=session
        )
    assert refused.json() == SET_UP_DUE
    who = await me(client, session)
    assert (who["email"], who["set_up_due"], who["two_step_sign_in_required"]) == ("nina@example.com", True, True)


async def test_set_up_in_a_set_up_session_asks_no_password_and_completing_it_gives_an_ordinary_session(client):
    await require_of_everyone(client)
    await add_user(client, "nina@example.com")
    session = auth_header(session_token_in(await sign_in(client, "nina@example.com")))

    async with from_elsewhere(client) as someone:
        begun = await someone.post("/auth/authenticator/set-up", json={}, headers=session)
    assert begun.status_code == 200, begun.text
    secret = begun.json()["secret"]
    completed = await complete_set_up(client, session, code_of(client, secret))

    assert completed.status_code == 200, completed.text
    assert len(set(completed.json()["recovery_codes"])) == 10
    ordinary = auth_header(session_token_in(completed))
    assert ordinary != session
    assert (await client.get("/hubs", headers=ordinary)).status_code == 200
    # The set-up session is over: what it was opened for is done.
    assert (await client.get("/auth/me", headers=session)).status_code == 401
    who = await me(client, ordinary)
    assert (who["has_authenticator"], who["set_up_due"]) == (True, False)
    # From now on sign-in is two-step, and its session is an ordinary one.
    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED
    with_code = await sign_in(client, "nina@example.com", code=code_of(client, secret))
    assert (await client.get("/hubs", headers=auth_header(session_token_in(with_code)))).status_code == 200


async def test_an_ordinary_session_is_still_asked_the_password_to_begin_set_up_and_is_kept_without_a_new_one(client):
    nina = await signed_in(client, await add_user(client, "nina@example.com"))

    async with from_elsewhere(client) as someone:
        refused = await someone.post("/auth/authenticator/set-up", json={}, headers=nina)
    assert refused.status_code == 400, refused.text
    assert refused.json()["code"] == "wrong_current_password"

    secret = (await begin_set_up(client, nina)).json()["secret"]
    completed = await complete_set_up(client, nina, code_of(client, secret))
    assert completed.status_code == 200, completed.text
    assert session_cookie_in(completed) is None
    assert (await client.get("/hubs", headers=nina)).status_code == 200


async def test_a_session_opened_before_the_requirement_was_set_keeps_answering(client):
    nina = await signed_in(client, await add_user(client, "nina@example.com"))

    await require_of_everyone(client)

    assert (await client.get("/hubs", headers=nina)).status_code == 200
    who = await me(client, nina)
    assert (who["has_authenticator"], who["set_up_due"], who["two_step_sign_in_required"]) == (False, False, True)


async def test_while_optional_who_am_i_says_so_and_sign_in_without_an_authenticator_is_an_ordinary_session(client):
    await add_user(client, "nina@example.com")

    session = auth_header(session_token_in(await sign_in(client, "nina@example.com")))

    assert (await client.get("/hubs", headers=session)).status_code == 200
    who = await me(client, session)
    assert (who["set_up_due"], who["two_step_sign_in_required"]) == (False, False)


async def test_a_user_with_an_authenticator_signs_in_with_password_and_code_whatever_the_requirement(client):
    _, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    root = await require_of_everyone(client)

    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED
    with_code = await sign_in(client, "nina@example.com", code=code_of(client, secret))
    assert with_code.status_code == 200, with_code.text
    assert (await client.get("/hubs", headers=auth_header(session_token_in(with_code)))).status_code == 200

    # Setting `optional` changes nobody's authenticator.
    assert (await set_requirement(client, root, "optional")).status_code == 200
    client.clock.pass_(seconds=30)
    assert (await sign_in(client, "nina@example.com")).json() == CODE_NEEDED
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200


# Accepting an invitation


async def test_accepting_an_invitation_while_required_gives_a_set_up_session_and_while_optional_an_ordinary_one(
    client, mailer
):
    root = await require_of_everyone(client)

    while_required = await accept(client, await invited(client, root, mailer, "nina@example.com"))

    assert while_required.status_code == 200, while_required.text
    session = auth_header(session_token_in(while_required))
    assert (await client.get("/hubs", headers=session)).json() == SET_UP_DUE
    assert (await me(client, session))["set_up_due"] is True

    assert (await set_requirement(client, root, "optional")).status_code == 200
    while_optional = await accept(client, await invited(client, root, mailer, "omar@example.com"))
    session = auth_header(session_token_in(while_optional))
    assert (await client.get("/hubs", headers=session)).status_code == 200
    assert (await me(client, session))["set_up_due"] is False


# Turning off and moving


async def test_turning_off_is_refused_while_required_and_allowed_again_once_optional_and_moving_works_in_both(client):
    nina, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    root = await require_of_everyone(client)

    refused = await turn_off(client, nina, code_of(client, secret))

    assert refused.status_code == 409, refused.text
    assert refused.json() == {
        "detail": "Two-step sign-in is required of everyone, so an authenticator cannot be turned off.",
        "code": "two_step_sign_in_required",
    }
    assert (await me(client, nina))["has_authenticator"] is True
    # The refusal spent no code and counted no failed sign-in.
    secret, _ = await move(client, nina, secret)
    assert (await sign_in(client, "nina@example.com", code=code_of(client, secret))).status_code == 200

    assert (await set_requirement(client, root, "optional")).status_code == 200
    client.clock.pass_(seconds=30)
    secret, _ = await move(client, nina, secret)
    assert (await turn_off(client, nina, code_of(client, secret))).status_code == 204
    assert (await sign_in(client, "nina@example.com")).status_code == 200
