"""A system administrator pseudonymises an account (NFR-11): its name and email are replaced by a pseudonym that never
changes, the account is deactivated, and what it wrote and asked is kept, naming the pseudonym. Nobody else may, and a
system administrator may not pseudonymise themselves. Each pseudonymisation is a security event."""


import pytest
from sqlalchemy import select, text

from course_work.models import QuestionRecord, User
from tests.api import WikiClient, add_system_administrator, security_events, sign_in_from_elsewhere
from tests.personal_data import EMAIL, NAME, a_person_with_data


async def pseudonymise(client: WikiClient, headers: dict, user_id: str):
    return await client.post(f"/users/{user_id}/pseudonymise", headers=headers)


async def rows_holding(client: WikiClient, value: str) -> list[str]:
    """The tables of the database with a row whose text holds `value`, in any letter case."""
    async with client.sessions() as session:
        tables = (
            await session.scalars(
                text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema() ORDER BY tablename")
            )
        ).all()
        return [
            table
            for table in tables
            if await session.scalar(text(f'SELECT count(*) FROM "{table}" t WHERE t::text ILIKE :value'), {"value": f"%{value}%"})
        ]


async def test_after_pseudonymisation_no_table_holds_the_name_or_the_email(client: WikiClient):
    world = await a_person_with_data(client)
    # What the test looks for is there to be found before.
    assert {"users", "invitations", "failed_sign_ins"} <= set(await rows_holding(client, EMAIL))
    assert await rows_holding(client, NAME) == ["users"]

    response = await pseudonymise(client, world.headers["root"], world.person["id"])

    assert response.status_code == 200, response.text
    assert await rows_holding(client, EMAIL) == []
    assert await rows_holding(client, NAME) == []
    assert await rows_holding(client, "Bob Brown") == ["users"]


async def test_the_account_is_deactivated_and_named_by_a_pseudonym_that_does_not_change(client: WikiClient):
    world = await a_person_with_data(client)

    first = (await pseudonymise(client, world.headers["root"], world.person["id"])).json()
    again = (await pseudonymise(client, world.headers["root"], world.person["id"])).json()

    assert first["is_active"] is False
    assert first["full_name"] not in (None, NAME) and first["email"] != EMAIL
    assert (first["full_name"], first["email"]) == (again["full_name"], again["email"])
    # Signed out, and the old address signs nobody in.
    assert (await client.get("/auth/me", headers=world.headers["alice"])).status_code == 401
    assert (await sign_in_from_elsewhere(client, EMAIL, "long-secure-password")).status_code == 401


async def test_versions_and_question_records_are_kept_and_name_the_pseudonym(client: WikiClient):
    world = await a_person_with_data(client)

    pseudonym = (await pseudonymise(client, world.headers["root"], world.person["id"])).json()

    versions = (await client.get(f"/hubs/{world.hub}/pages/{world.page}/versions", headers=world.headers["bob"])).json()
    first = next(v for v in versions if v["version_number"] == 1)
    assert first["created_by"] == {"id": pseudonym["id"], "email": pseudonym["email"], "full_name": pseudonym["full_name"]}
    async with client.sessions() as session:
        askers = (await session.execute(select(User.full_name).join(QuestionRecord, QuestionRecord.asker_id == User.id))).scalars().all()
    assert sorted(askers) == sorted([pseudonym["full_name"], "Bob Brown"])


async def test_each_pseudonymisation_is_a_security_event(client: WikiClient):
    world = await a_person_with_data(client)

    await pseudonymise(client, world.headers["root"], world.person["id"])

    [event] = await security_events(client, type="account_pseudonymised")
    assert (event["outcome"], event["object_type"], event["object_id"]) == ("success", "user", world.person["id"])
    assert event["actor"]["email"] == "root@example.com"


@pytest.mark.parametrize("who", ["alice", "bob"])
async def test_nobody_but_a_system_administrator_pseudonymises_an_account(client: WikiClient, who: str):
    world = await a_person_with_data(client)

    response = await pseudonymise(client, world.headers[who], world.person["id"])

    assert response.status_code == 403
    assert await rows_holding(client, NAME) == ["users"]


async def test_a_system_administrator_may_not_pseudonymise_themselves_but_may_another(client: WikiClient):
    world = await a_person_with_data(client)
    other = await add_system_administrator(client, "other@example.com")

    themselves = await pseudonymise(client, world.headers["root"], (await client.get("/auth/me", headers=world.headers["root"])).json()["id"])
    peer = await pseudonymise(client, world.headers["root"], other["id"])

    assert themselves.status_code == 400
    assert peer.status_code == 200
    assert (await pseudonymise(client, world.headers["root"], "00000000-0000-0000-0000-000000000000")).status_code == 404
