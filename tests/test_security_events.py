"""Security events are kept in the database, append-only, and a system administrator reads them (FR-21, SR-14).

One module records an event, `course_work.security_events`: it adds the event to the caller's session, so the event
commits with the act, and writes the same line to the application log once it is committed. The events are read back
through the system administrator's route, newest first, 50 a page.
"""

import importlib.util
import logging
from datetime import datetime
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from course_work import security_events
from course_work.models import Hub, User
from course_work.security_events import EventType, ObjectType, Outcome
from tests.api import add_first_system_administrator, add_system_administrator, add_user, signed_in

MIGRATION = Path(__file__).parent.parent / "migrations" / "versions" / "0043_security_events.py"


async def _wiki(client) -> dict:
    """The first system administrator, a second one, an ordinary user and the hubs "Starter Hub" and "Tea"."""
    admin = await add_first_system_administrator(client, "admin@example.com")
    other = await add_system_administrator(client, "other@example.com", full_name="Other Admin")
    user = await add_user(client, "user@example.com")
    async with client.sessions() as session:
        tea = Hub(name="Tea")
        session.add(tea)
        await session.commit()
        starter = await session.scalar(select(Hub).where(Hub.name == "Starter Hub"))
    return {"admin": admin, "other": other, "user": user, "tea": tea.id, "starter": starter.id}


async def _record(client, event_type: EventType, *, actor: str | None = None, **given) -> None:
    """Record one event through the module, in a transaction of its own."""
    async with client.sessions() as session:
        user = await session.get(User, UUID(actor)) if actor else None
        await security_events.record(session, event_type, actor=user, **given)
        await session.commit()


def _cloud(client):
    """The cloud provider of the fake registry."""
    return next(p for p in client.providers.model_giver.providers if p.name == "cloud")


async def _events(client, headers, *, readings: bool = False, **query) -> dict:
    """A page of the events; the test's own earlier readings, each an event, left out unless `readings` or asked for
    by type."""
    read = await client.get("/admin/security-events", headers=headers, params=query)
    assert read.status_code == 200, read.text
    body = read.json()
    if not readings and query.get("type") != "security_events_viewed":
        body["events"] = [e for e in body["events"] if e["type"] != "security_events_viewed"]
    return body


# ---------- the first source: switching a provider off and on ----------


async def test_switching_a_provider_off_and_on_each_appears_with_who_what_how_where_and_when(client):
    wiki = await _wiki(client)
    admin = await signed_in(client, wiki["admin"])

    assert (await client.post("/admin/providers/cloud/switch-off", headers=admin)).status_code == 200
    assert (await client.post("/admin/providers/cloud/switch-on", headers=admin)).status_code == 200

    read = await _events(client, admin)
    for event in read["events"]:
        assert event.pop("occurred_at")
    assert read == {
        "events": [
            {
                "type": "provider_switched_on",
                "actor": {"id": wiki["admin"]["id"], "name": "admin", "email": "admin@example.com"},
                "actor_email": None,
                "by_operator": False,
                "object_type": "provider",
                "object_id": "cloud",
                "hub": None,
                "outcome": "success",
                "source_address": "127.0.0.1",
                "details": {},
            },
            {
                "type": "provider_switched_off",
                "actor": {"id": wiki["admin"]["id"], "name": "admin", "email": "admin@example.com"},
                "actor_email": None,
                "by_operator": False,
                "object_type": "provider",
                "object_id": "cloud",
                "hub": None,
                "outcome": "success",
                "source_address": "127.0.0.1",
                "details": {"hubs_given_the_default": 0},
            },
        ],
        "page": 1,
        "pages": 1,
        "total": 2,
    }


async def test_an_event_still_writes_its_line_to_the_application_log_once_committed(client, caplog):
    wiki = await _wiki(client)
    caplog.set_level(logging.WARNING)

    await client.post("/admin/providers/cloud/switch-off", headers=await signed_in(client, wiki["admin"]))

    (event,) = (await _events(client, await signed_in(client, wiki["admin"])))["events"]
    assert [r.getMessage() for r in caplog.records if r.getMessage().startswith("Provider")] == [
        f"Provider 'cloud' switched off by 'admin@example.com' at {datetime.fromisoformat(event['occurred_at']).isoformat()}"
    ]


async def test_an_event_of_an_act_that_rolls_back_is_neither_kept_nor_logged(client, caplog):
    wiki = await _wiki(client)
    caplog.set_level(logging.WARNING)

    async with client.sessions() as session:
        user = await session.get(User, UUID(wiki["admin"]["id"]))
        await security_events.record(session, EventType.provider_switched_on, actor=user, target=_cloud(client))
        await session.rollback()

    assert (await _events(client, await signed_in(client, wiki["admin"])))["events"] == []
    assert not [r for r in caplog.records if r.getMessage().startswith("Provider")]


# ---------- append-only ----------


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE security_events SET outcome = 'failure'",
        "DELETE FROM security_events",
        "TRUNCATE security_events",
    ],
)
async def test_the_database_refuses_to_change_or_remove_an_event(client, statement):
    wiki = await _wiki(client)
    await client.post("/admin/providers/cloud/switch-off", headers=await signed_in(client, wiki["admin"]))

    # The connection is the superuser's, who owns the table: triggers hold for every role.
    async with client.sessions() as session:
        with pytest.raises(DBAPIError, match="append-only"):
            await session.execute(text(statement))

    assert (await _events(client, await signed_in(client, wiki["admin"])))["total"] == 1


def test_the_migration_installs_the_same_trigger_sql_as_the_model():
    spec = importlib.util.spec_from_file_location("migration_0043", MIGRATION)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    assert migration.APPEND_ONLY == security_events.APPEND_ONLY


# ---------- the details are a closed set of short values ----------


@pytest.mark.parametrize(
    "details",
    [
        {"question": 1},  # not a detail of the type
        {"hubs_given_the_default": "What is our leave policy?"},  # text, where a count is due
    ],
)
async def test_an_event_refuses_details_outside_its_types_closed_set(client, details):
    wiki = await _wiki(client)

    with pytest.raises((TypeError, ValueError)):
        await _record(client, EventType.provider_switched_off, actor=wiki["admin"]["id"], target=_cloud(client), details=details)

    assert (await _events(client, await signed_in(client, wiki["admin"])))["events"] == []


async def test_a_detail_that_is_a_value_of_an_enumeration_refuses_free_text(client):
    wiki = await _wiki(client)

    with pytest.raises(TypeError):
        await _record(
            client,
            EventType.member_removed,
            actor=wiki["admin"]["id"],
            target=(ObjectType.hub, wiki["tea"]),
            details={"role": "What is our leave policy?"},
        )


async def test_an_event_refuses_an_object_given_as_free_text(client):
    wiki = await _wiki(client)

    with pytest.raises(TypeError):
        await _record(client, EventType.provider_switched_off, actor=wiki["admin"]["id"], target=(ObjectType.hub, "Tea"))


# ---------- reading them ----------


async def test_the_events_are_filtered_by_type_hub_person_outcome_and_period_newest_first(client):
    wiki = await _wiki(client)
    admin = await signed_in(client, wiki["admin"])
    await _record(client, EventType.provider_switched_off, actor=wiki["admin"]["id"], target=_cloud(client))
    await _record(
        client,
        EventType.provider_switched_on,
        actor=wiki["other"]["id"],
        target=(ObjectType.hub, wiki["tea"]),
        hub=wiki["tea"],
        outcome=Outcome.refused,
        source_address="10.0.0.7",
    )
    await _record(
        client,
        EventType.provider_switched_on,
        actor=wiki["admin"]["id"],
        target=(ObjectType.hub, wiki["starter"]),
        hub=wiki["starter"],
        outcome=Outcome.failure,
    )

    def described(read: dict) -> list[tuple]:
        return [
            (event["type"], event["actor"]["email"], event["hub"] and event["hub"]["name"], event["outcome"])
            for event in read["events"]
        ]

    everything = await _events(client, admin)
    assert described(everything) == [
        ("provider_switched_on", "admin@example.com", "Starter Hub", "failure"),
        ("provider_switched_on", "other@example.com", "Tea", "refused"),
        ("provider_switched_off", "admin@example.com", None, "success"),
    ]
    assert everything["events"][1]["hub"] == {"id": str(wiki["tea"]), "name": "Tea"}
    assert everything["events"][1]["actor"]["name"] == "Other Admin"
    assert everything["events"][1]["source_address"] == "10.0.0.7"
    assert described(await _events(client, admin, type="provider_switched_off")) == [
        ("provider_switched_off", "admin@example.com", None, "success")
    ]
    assert described(await _events(client, admin, hub_id=str(wiki["tea"]))) == [
        ("provider_switched_on", "other@example.com", "Tea", "refused")
    ]
    assert [e["actor"]["email"] for e in (await _events(client, admin, actor_id=wiki["admin"]["id"]))["events"]] == [
        "admin@example.com",
        "admin@example.com",
    ]
    assert [e["outcome"] for e in (await _events(client, admin, outcome="failure"))["events"]] == ["failure"]
    middle = everything["events"][1]["occurred_at"]
    # From inclusive, to exclusive.
    assert [e["outcome"] for e in (await _events(client, admin, **{"from": middle}))["events"]] == [
        "failure",
        "refused",
    ]
    assert [e["outcome"] for e in (await _events(client, admin, to=middle))["events"]] == ["success"]


async def test_the_events_come_50_a_page(client):
    wiki = await _wiki(client)
    admin = await signed_in(client, wiki["admin"])
    async with client.sessions() as session:
        user = await session.get(User, UUID(wiki["admin"]["id"]))
        for _ in range(51):
            await security_events.record(session, EventType.provider_switched_on, actor=user, target=_cloud(client))
        await session.commit()
    await _record(client, EventType.provider_switched_off, actor=wiki["admin"]["id"], target=_cloud(client))

    first = await _events(client, admin, readings=True)
    second = await _events(client, admin, readings=True, page=2)
    beyond = await _events(client, admin, readings=True, page=3)

    assert (len(first["events"]), first["page"], first["pages"], first["total"]) == (50, 1, 2, 52)
    assert first["events"][0]["type"] == "provider_switched_off"
    # The first reading is an event of its own, the newest: one more on the second page.
    assert (len(second["events"]), second["page"], second["pages"], second["total"]) == (3, 2, 2, 53)
    assert beyond["events"] == []


async def test_only_a_system_administrator_reads_the_events(client):
    wiki = await _wiki(client)

    refused = await client.get("/admin/security-events", headers=await signed_in(client, wiki["user"]))
    anonymous = await client.get("/admin/security-events")

    assert (refused.status_code, refused.json()["detail"]) == (403, "Administrator access required")
    assert anonymous.status_code == 401


async def test_each_page_read_is_one_security_events_viewed_event_with_its_filters_not_on_the_page_it_reads(client):
    w = await _wiki(client)
    admin = await signed_in(client, w["admin"])
    other = await signed_in(client, w["other"])

    first = await _events(client, admin)
    assert all(e["type"] != "security_events_viewed" for e in first["events"])
    await _events(
        client,
        admin,
        type="hub_created",
        hub_id=str(w["tea"]),
        actor_id=w["user"]["id"],
        outcome="success",
        page=2,
        **{"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"},
    )
    assert (await client.get("/admin/security-events", headers=await signed_in(client, w["user"]))).status_code == 403

    read = (await _events(client, other, type="security_events_viewed"))["events"]
    assert [(e["actor"]["email"], e["hub"], e["outcome"], e["details"]) for e in read] == [
        (
            "admin@example.com",
            None,
            "success",
            {
                "type": "hub_created",
                "hub_id": str(w["tea"]),
                "actor_id": w["user"]["id"],
                "outcome": "success",
                "from": "2026-11-01T00:00:00+00:00",
                "to": "2026-12-01T00:00:00+00:00",
                "page": 2,
            },
        ),
        ("admin@example.com", None, "success", {"page": 1}),
    ]
