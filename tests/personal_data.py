from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


from course_work.models import Invitation, InvitationStatus
from tests.api import (
    WikiClient,
    add_first_system_administrator,
    add_user,
    run_the_worker,
    sign_in_from_elsewhere,
    signed_in,
    token_of,
)
from tests.chat import ask, start_session
from tests.hubs import add_member, create_hub

NAME = "Alice Liddell"
EMAIL = "alice@example.com"


@dataclass
class World:
    hub: str
    page: str
    person: dict
    headers: dict[str, dict]


async def a_person_with_data(client: WikiClient) -> World:
    """Alice, an editor of a hub, wrote the first version of a page Bob changed, asked a question in a chat session of
    hers, was invited by her email and once failed to sign in; Bob, an editor too, asked one of his own."""
    root = await add_first_system_administrator(client, "root@example.com")
    alice = await add_user(client, EMAIL, full_name=NAME)
    bob = await add_user(client, "bob@example.com", full_name="Bob Brown")
    headers = {who: await signed_in(client, person) for who, person in (("root", root), ("alice", alice), ("bob", bob))}
    hub = (await create_hub(client, token_of(headers["root"]), "Handbook"))["id"]
    for person in (alice, bob):
        await add_member(client, token_of(headers["root"]), hub, person["id"], "editor")
    created = await client.post(f"/hubs/{hub}/pages", headers=headers["alice"], json={"title": "Tea", "content": "At ten."})
    assert created.status_code == 201, created.text
    page = created.json()["id"]
    changed = await client.patch(f"/hubs/{hub}/pages/{page}", headers=headers["bob"], json={"content": "At eleven."})
    assert changed.is_success, changed.text
    # Found by the questions below, which are answered.
    await run_the_worker(client)
    for who in ("alice", "bob"):
        asked = await ask(client, token_of(headers[who]), await start_session(client, token_of(headers[who]), hub), f"When is tea, says {who}?")
        assert asked.status_code == 200, asked.text
    async with client.sessions() as session:
        session.add(
            Invitation(
                email=EMAIL,
                token_hash="0" * 64,
                expires_at=datetime.now(UTC) + timedelta(days=1),
                status=InvitationStatus.accepted,
            )
        )
        await session.commit()
    assert (await sign_in_from_elsewhere(client, EMAIL)).status_code == 401
    return World(hub, page, alice, headers)
