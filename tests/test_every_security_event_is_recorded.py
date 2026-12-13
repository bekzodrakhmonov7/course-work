"""Every security event the wiki writes is recorded, refusals of access in a hub and outside one too (FR-21, SR-14).

Each source is read back through the system administrator's route, newest first, as `test_security_events` reads the
first one. The sources tested elsewhere read it there: lockouts, unlock links and the two-step sign-in events in their
own tests, the content scan's in `test_content_scan`, a hub's model changes in `test_a_hubs_model_policy` and
`test_at_start`, a member removed in `test_removing_a_member`, a default model named and a limit set in
`test_defaults_and_limits`.
"""

import os
from uuid import UUID

from sqlalchemy import select

from course_work.data_keys import DataKeys
from course_work.main import create_app
from course_work.models import Hub, HubMembership, HubRole
from course_work.re_encrypt import re_encrypt
from course_work.services.storage import FileStorage
from tests.accounts import sessions_as
from tests.api import (
    PASSWORD,
    WRONG_PASSWORD,
    add_first_system_administrator,
    add_user,
    from_elsewhere,
    security_events,
    signed_in,
    token_in,
)
from tests.data_keys import key_line
from tests.two_step import add_user_with_recovery_codes, code_of, new_recovery_codes

FIELDS = ("type", "actor_email", "by_operator", "object_type", "object_id", "outcome", "details")
NEW_PASSWORD = "another-long-secure-password"


async def _admin(client) -> dict:
    return await add_first_system_administrator(client, "admin@example.com")


async def _events(client, **query) -> list[dict]:
    """The events, newest first, each with its fields, who acted and in which hub."""
    return [
        {key: event[key] for key in FIELDS}
        | {"by": event["actor"] and event["actor"]["email"], "hub": event["hub"] and event["hub"]["name"]}
        for event in await security_events(client, **query)
    ]


def _event(
    type_: str,
    *,
    by=None,
    actor_email=None,
    by_operator=False,
    object_type=None,
    object_id=None,
    outcome="success",
    hub=None,
    **details,
):
    return {
        "type": type_,
        "actor_email": actor_email,
        "by_operator": by_operator,
        "object_type": object_type,
        "object_id": object_id,
        "outcome": outcome,
        "details": details,
        "by": by,
        "hub": hub,
    }


async def _starter(client) -> UUID:
    async with client.sessions() as session:
        return await session.scalar(select(Hub.id).where(Hub.name == "Starter Hub"))


async def _member(client, hub_id: UUID, user: dict, role: HubRole) -> None:
    async with client.sessions() as session:
        session.add(HubMembership(hub_id=hub_id, user_id=UUID(user["id"]), role=role))
        await session.commit()


# ---------- signing in ----------


async def test_signing_in_and_failing_to_are_recorded_with_the_address_and_no_actor_for_an_address_without_an_account(
    client,
):
    await _admin(client)
    nina = await add_user(client, "nina@example.com")
    gone = await add_user(client, "gone@example.com", is_active=False)

    async with from_elsewhere(client) as someone:
        assert (await someone.post("/auth/token", data={"username": "Nobody@Example.com", "password": PASSWORD})).status_code == 401
        assert (await someone.post("/auth/token", data={"username": nina["email"], "password": WRONG_PASSWORD})).status_code == 401
        assert (await someone.post("/auth/token", data={"username": gone["email"], "password": PASSWORD})).status_code == 403
        assert (await someone.post("/auth/token", data={"username": nina["email"], "password": PASSWORD})).status_code == 200

    assert await _events(client) == [
        _event("sign_in_succeeded", by="nina@example.com", object_type="user", object_id=nina["id"]),
        _event("sign_in_failed", by="gone@example.com", object_type="user", object_id=gone["id"], outcome="failure", reason="deactivated"),
        _event("sign_in_failed", by="nina@example.com", object_type="user", object_id=nina["id"], outcome="failure", reason="wrong_password"),
        _event("sign_in_failed", actor_email="Nobody@Example.com", outcome="failure", reason="no_account"),
    ]
    nobody = (await security_events(client))[-1]
    assert nobody["actor"] is None
    assert nobody["source_address"].startswith("10.")


async def test_a_sign_in_refused_during_a_lockout_is_kept_although_it_changes_nothing(client):
    await _admin(client)
    nina = await add_user(client, "nina@example.com")
    async with from_elsewhere(client) as someone:
        for _ in range(5):
            await someone.post("/auth/token", data={"username": nina["email"], "password": WRONG_PASSWORD})
    async with from_elsewhere(client) as someone:
        assert (await someone.post("/auth/token", data={"username": nina["email"], "password": PASSWORD})).status_code == 429

    newest, lockout = (await _events(client))[:2]
    assert newest == _event("sign_in_failed", actor_email="nina@example.com", outcome="refused", reason="locked_out")
    assert lockout == _event(
        "lockout_started",
        by="nina@example.com",
        object_type="user",
        object_id=nina["id"],
        outcome="refused",
        failed_sign_ins=5,
        locked_until="2026-11-17T09:45:00+00:00",
    )


# ---------- two-step sign-in ----------


async def test_a_new_set_of_recovery_codes_and_forgetting_the_remembered_browsers_are_recorded(client):
    await _admin(client)
    header, secret, _ = await add_user_with_recovery_codes(client, "nina@example.com")
    client.clock.pass_(seconds=30)
    nina = (await client.get("/auth/me", headers=header)).json()

    assert (await new_recovery_codes(client, header, code_of(client, secret))).status_code == 200
    assert (await client.delete("/auth/remembered-browsers", headers=header)).status_code == 204

    user = {"by": "nina@example.com", "object_type": "user", "object_id": nina["id"]}
    assert (await _events(client))[:3] == [
        _event("remembered_browsers_forgotten", **user),
        _event("recovery_codes_renewed", **user),
        _event("authenticator_set_up", **user),
    ]


# ---------- invitations, reset links and passwords ----------


async def test_an_invitation_sent_again_revoked_and_accepted_is_recorded_each_time(client):
    admin = await signed_in(client, await _admin(client))

    assert (await client.post("/invitations", json={"email": "nina@example.com"}, headers=admin)).status_code == 201
    omar = await client.post("/invitations", json={"email": "omar@example.com", "role": "admin"}, headers=admin)
    nina_id = (await client.get("/invitations", headers=admin)).json()[1]["id"]
    assert (await client.post(f"/invitations/{nina_id}/resend", headers=admin)).status_code == 200
    assert (await client.delete(f"/invitations/{omar.json()['id']}", headers=admin)).status_code == 204
    accepted = await client.post(
        "/invitations/accept",
        json={"token": token_in(client.mailer.sent[-1]), "full_name": "Nina", "password": NEW_PASSWORD},
    )
    assert accepted.status_code == 200, accepted.text

    events = await _events(client)
    sent = {"object_type": "invitation", "object_id": nina_id}
    assert events == [
        _event("invitation_accepted", by="nina@example.com", **sent, role="user"),
        _event("invitation_revoked", by="admin@example.com", object_type="invitation", object_id=omar.json()["id"]),
        _event("invitation_resent", by="admin@example.com", **sent),
        _event("invitation_sent", by="admin@example.com", object_type="invitation", object_id=omar.json()["id"], role="admin"),
        _event("invitation_sent", by="admin@example.com", **sent, role="user"),
    ]


async def test_a_reset_link_sent_and_used_and_a_changed_password_are_recorded(client):
    await _admin(client)
    nina = await add_user(client, "nina@example.com")

    async with from_elsewhere(client) as someone:
        assert (await someone.post("/auth/password-reset", json={"email": nina["email"]})).status_code == 204
        token = token_in(client.mailer.sent[-1])
        reset = await someone.post("/auth/password-reset/confirm", json={"token": token, "password": NEW_PASSWORD})
        assert reset.status_code == 204, reset.text
        changed = await someone.post(
            "/auth/password",
            json={"current_password": NEW_PASSWORD, "new_password": PASSWORD},
            headers=await signed_in(client, nina),
        )
        assert changed.status_code == 204, changed.text

    user = {"by": "nina@example.com", "object_type": "user", "object_id": nina["id"]}
    assert await _events(client) == [
        _event("password_changed", **user),
        _event("password_reset", **user),
        _event("password_reset_link_sent", **user),
    ]


async def test_a_reset_link_that_cannot_be_used_is_a_failed_reset_of_its_user_or_of_nobody(client):
    await _admin(client)
    nina = await add_user(client, "nina@example.com")
    async with from_elsewhere(client) as someone:
        assert (await someone.post("/auth/password-reset", json={"email": nina["email"]})).status_code == 204
    token = token_in(client.mailer.sent[-1])
    client.clock.pass_(hours=1)

    async with from_elsewhere(client) as someone:
        for used in (token, "no-such-token"):
            answer = await someone.post("/auth/password-reset/confirm", json={"token": used, "password": NEW_PASSWORD})
            assert answer.status_code == 410

    assert (await _events(client))[:2] == [
        _event("password_reset", outcome="failure"),
        _event("password_reset", by="nina@example.com", object_type="user", object_id=nina["id"], outcome="failure"),
    ]


async def test_an_unlock_link_that_cannot_be_used_is_a_failed_unlock_of_its_user_or_of_nobody(client):
    await _admin(client)
    nina = await add_user(client, "nina@example.com")
    async with from_elsewhere(client) as someone:
        for _ in range(5):
            await someone.post("/auth/token", data={"username": nina["email"], "password": WRONG_PASSWORD})
    async with from_elsewhere(client) as someone:
        assert (await someone.post("/auth/unlock-link", json={"email": nina["email"]})).status_code == 204
    token = token_in(client.mailer.sent[-1])
    client.clock.pass_(minutes=15)

    async with from_elsewhere(client) as someone:
        for used in (token, "no-such-token"):
            assert (await someone.post("/auth/unlock", json={"token": used})).status_code == 410

    assert (await _events(client))[:2] == [
        _event("unlock_link_used", outcome="failure"),
        _event("unlock_link_used", by="nina@example.com", object_type="user", object_id=nina["id"], outcome="failure"),
    ]


# ---------- accounts and global roles ----------


async def test_a_change_of_an_account_and_of_a_global_role_are_recorded_and_a_save_that_changes_nothing_is_not(client):
    admin = await signed_in(client, await _admin(client))
    nina = await add_user(client, "nina@example.com")

    for change in ({"full_name": "Nina N."}, {"role": "admin"}, {"is_active": False}, {"full_name": "Nina N."}):
        assert (await client.patch(f"/users/{nina['id']}", json=change, headers=admin)).status_code == 200

    user = {"by": "admin@example.com", "object_type": "user", "object_id": nina["id"]}
    assert await _events(client) == [
        _event("account_changed", **user, active=False),
        _event("global_role_changed", **user, before="user", after="admin"),
        _event("account_changed", **user, name_changed=True),
    ]


# ---------- hubs and memberships ----------


async def test_creating_archiving_and_bringing_back_a_hub_and_giving_hub_roles_are_recorded(client):
    root = await _admin(client)
    admin = await signed_in(client, root)
    nina = await add_user(client, "nina@example.com")
    omar = await add_user(client, "omar@example.com")

    created = await client.post("/hubs", json={"name": "Tea", "hub_administrator_id": nina["id"]}, headers=admin)
    assert created.status_code == 201, created.text
    tea = created.json()["id"]
    added = await client.post(f"/hubs/{tea}/members", json={"user_id": omar["id"], "role": "viewer"}, headers=await signed_in(client, nina))
    assert added.status_code == 200, added.text
    assert (await client.post(f"/hubs/{tea}/members", json={"user_id": omar["id"], "role": "editor"}, headers=await signed_in(client, nina))).status_code == 200
    assert (await client.post(f"/admin/hubs/{tea}/archive", headers=admin)).status_code == 200
    assert (await client.post(f"/admin/hubs/{tea}/bring-back", headers=admin)).status_code == 200

    hub = {"object_type": "hub", "object_id": tea, "hub": "Tea"}
    assert await _events(client) == [
        _event("hub_brought_back", by="admin@example.com", **hub),
        _event("hub_archived", by="admin@example.com", **hub),
        _event("hub_role_given", by="nina@example.com", object_type="user", object_id=omar["id"], hub="Tea", role="editor", before="viewer"),
        _event("hub_role_given", by="nina@example.com", object_type="user", object_id=omar["id"], hub="Tea", role="viewer"),
        _event("hub_role_given", by="admin@example.com", object_type="user", object_id=nina["id"], hub="Tea", role="admin", by_system_administrator=True),
        _event("hub_created", by="admin@example.com", **hub, policy="local_only", embedding_model="local/fake-embedding"),
    ]


async def test_naming_a_hub_administrator_of_a_hub_without_one_is_recorded(client):
    admin = await signed_in(client, await _admin(client))
    nina = await add_user(client, "nina@example.com")
    async with client.sessions() as session:
        tea = Hub(name="Tea")
        session.add(tea)
        await session.commit()

    named = await client.post(f"/admin/hubs/{tea.id}/hub-administrator", json={"user_id": nina["id"]}, headers=admin)
    assert named.status_code == 200, named.text

    assert await _events(client) == [
        _event("hub_role_given", by="admin@example.com", object_type="user", object_id=nina["id"], hub="Tea", role="admin", by_system_administrator=True),
    ]


# ---------- the periods ----------


async def test_the_period_of_restoring_and_that_of_question_records_with_the_ai_notice_are_recorded(client):
    admin = await signed_in(client, await _admin(client))

    assert (await client.put("/admin/period-of-restoring", json={"restorable_days": 10}, headers=admin)).status_code == 200
    assert (await client.put("/admin/question-records-period", json={"kept_days": 90}, headers=admin)).status_code == 200

    assert await _events(client) == [
        _event("question_records_period_set", by="admin@example.com", days_before=365, days_after=90),
        _event("restoring_period_set", by="admin@example.com", days_before=30, days_after=10),
    ]


# ---------- refusals of the hub-access module ----------


async def test_a_refusal_of_the_hub_access_module_is_one_event_naming_its_act_and_hub(client):
    await _admin(client)
    starter = await _starter(client)
    viewer = await add_user(client, "viewer@example.com")
    stranger = await add_user(client, "stranger@example.com")
    await _member(client, starter, viewer, HubRole.viewer)

    assert (await client.get(f"/hubs/{starter}/members", headers=await signed_in(client, viewer))).status_code == 403
    assert (await client.get(f"/hubs/{starter}", headers=await signed_in(client, stranger))).status_code == 403
    assert (await client.get(f"/hubs/{starter}", headers=await signed_in(client, viewer))).status_code == 200

    hub = {"object_type": "hub", "object_id": str(starter), "hub": "Starter Hub", "outcome": "refused"}
    assert await _events(client) == [
        _event("hub_access_refused", by="stranger@example.com", **hub, act="read", refusal="NotAMember"),
        _event("hub_access_refused", by="viewer@example.com", **hub, act="administer", refusal="InsufficientHubRole"),
    ]


async def test_a_refused_act_keeps_its_event_although_its_transaction_rolls_back_and_names_the_act_asked(client):
    root = await _admin(client)
    starter = await _starter(client)
    page = (await client.get(f"/hubs/{starter}/pages", headers=await signed_in(client, root))).json()[0]["id"]
    assert (await client.post(f"/admin/hubs/{starter}/archive", headers=await signed_in(client, root))).status_code == 200

    # Deleting a page asks `dispose_of`, which asks `change`; the act named is the one asked.
    refused = await client.delete(f"/hubs/{starter}/pages/{page}", headers=await signed_in(client, root))

    assert refused.status_code == 403
    assert (await client.get(f"/hubs/{starter}/pages/{page}", headers=await signed_in(client, root))).status_code == 200
    assert (await _events(client))[0] == _event(
        "hub_access_refused",
        by="admin@example.com",
        object_type="hub",
        object_id=str(starter),
        hub="Starter Hub",
        outcome="refused",
        act="dispose_of",
        refusal="HubReadOnly",
    )


# ---------- refusals of access outside the hub-access module ----------


def _refused(act: str, refusal: str, *, by=None, object_type=None, object_id=None, hub=None):
    return _event(
        "access_refused", by=by, object_type=object_type, object_id=object_id, hub=hub, outcome="refused", act=act,
        refusal=refusal,
    )


async def test_a_request_without_a_session_is_an_event_without_an_actor_naming_what_it_asked_and_from_where(client):
    root = await _admin(client)
    starter = await _starter(client)
    page = (await client.get(f"/hubs/{starter}/pages", headers=await signed_in(client, root))).json()[0]["id"]

    async with from_elsewhere(client) as someone:
        assert (await someone.get(f"/hubs/{starter}/pages/{page}")).status_code == 401

    assert await _events(client) == [
        _refused("read_page", "not_signed_in", object_type="page", object_id=page, hub="Starter Hub"),
    ]
    nobody = (await security_events(client))[0]
    assert nobody["actor"] is None
    assert nobody["source_address"].startswith("10.")


async def test_a_refusal_keeps_nothing_written_in_its_address_or_body_but_identifiers_and_the_names_of_providers(client):
    await _admin(client)

    async with from_elsewhere(client) as someone:
        assert (await someone.post("/admin/providers/my secret plan/switch-off")).status_code == 401
        assert (await someone.post("/admin/providers/cloud/switch-off", json={"note": "my secret plan"})).status_code == 401
        assert (await someone.get("/hubs/my secret plan/pages")).status_code == 401

    assert await _events(client) == [
        _refused("list_pages", "not_signed_in"),
        _refused("switch_provider_off", "not_signed_in", object_type="provider", object_id="cloud"),
        _refused("switch_provider_off", "not_signed_in"),
    ]


async def test_a_route_of_system_administrators_refused_to_a_user_is_an_event(client):
    await _admin(client)
    nina = await add_user(client, "nina@example.com")

    assert (await client.get("/users", headers=await signed_in(client, nina))).status_code == 403

    assert await _events(client) == [_refused("list_users", "not_administrator", by="nina@example.com")]


async def test_another_persons_data_refused_to_a_user_is_an_event_naming_that_person(client):
    root = await _admin(client)
    nina = await add_user(client, "nina@example.com")

    assert (await client.get(f"/users/{root['id']}/personal-data", headers=await signed_in(client, nina))).status_code == 403

    assert await _events(client) == [
        _refused("export_personal_data", "not_the_person", by="nina@example.com", object_type="user", object_id=root["id"]),
    ]


async def test_a_hub_that_does_not_exist_is_an_event_naming_the_hub_asked_for_but_in_no_hub(client):
    root = await _admin(client)
    nowhere = str(UUID(int=1))

    assert (await client.get(f"/hubs/{nowhere}", headers=await signed_in(client, root))).status_code == 404
    assert (await client.post(f"/admin/hubs/{nowhere}/archive", headers=await signed_in(client, root))).status_code == 404

    hub = {"by": "admin@example.com", "object_type": "hub", "object_id": nowhere}
    assert await _events(client) == [
        _refused("archive_hub", "not_found", **hub),
        _refused("read_hub", "not_found", **hub),
    ]


# ---------- the data keys ----------


async def test_a_newer_data_key_seen_at_the_apis_start_and_the_stored_data_re_encrypted_are_the_operators(
    client, tmp_path
):
    await _admin(client)
    await FileStorage(tmp_path, DataKeys.parse(os.environ["WIKI_DATA_KEYS"])).upload_file("a/b", b"a file")
    keys = DataKeys.parse(f"{os.environ['WIKI_DATA_KEYS']}\n{key_line(2)}")
    app = create_app()
    app.state.sessions = sessions_as(client.sessions, "api")
    app.state.model_giver = client.providers.model_giver
    app.state.now = client.clock
    app.state.data_keys = keys

    async with app.router.lifespan_context(app):
        pass
    await re_encrypt(sessions_as(client.sessions, "api"), storage=FileStorage(tmp_path, keys), data_keys=keys)

    assert await _events(client) == [
        _event(
            "stored_data_re_encrypted",
            by_operator=True,
            key_number=2,
            attachment_files=1,
            authenticator_secrets=0,
            access_keys=0,
            setting_secrets=0,
        ),
        _event("data_key_added", by_operator=True, key_number=2),
    ]
