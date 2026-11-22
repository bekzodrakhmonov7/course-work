"""Two hub administrators stepping down at the same time leave the hub one of them (ADR 0008).

Each change of the hub's hub administrators waits for the other one in progress, so the second sees the first done.
The other change is made in a second session, held open while this one is tried.
"""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import delete

from course_work.hub_administrators import LAST_ACTIVE_HUB_ADMINISTRATOR, give_hub_role, lock_hub, remove_member
from course_work.models import Hub, HubMembership, HubRole, User


async def _hub_with_two_hub_administrators(sessions) -> tuple[Hub, User, User]:
    async with sessions() as session:
        first = User(email="first@example.com", password_hash="x")
        second = User(email="second@example.com", password_hash="x")
        hub = Hub(name="Hub")
        session.add_all([first, second, hub])
        await session.flush()
        session.add_all(
            [HubMembership(hub_id=hub.id, user_id=u.id, role=HubRole.admin) for u in (first, second)]
        )
        await session.commit()
        return hub, first, second


async def _lower_the_hub_role(session, hub: Hub, user: User) -> None:
    await give_hub_role(session, hub.id, user.id, HubRole.editor, by=user)


async def _remove(session, hub: Hub, user: User) -> None:
    await remove_member(session, hub.id, user.id, by=user)


@pytest.mark.parametrize("step_down", [_lower_the_hub_role, _remove], ids=["lower the hub role", "remove"])
async def test_a_hub_administrator_stepping_down_while_the_other_does_is_refused_once_the_other_is_done(
    sessions, step_down
):
    hub, first, second = await _hub_with_two_hub_administrators(sessions)

    async with sessions() as other, sessions() as this:
        # The second hub administrator's removal is in progress and not yet committed.
        await lock_hub(other, hub.id)
        await other.execute(delete(HubMembership).where(HubMembership.user_id == second.id))

        attempt = asyncio.create_task(step_down(this, hub, first))
        await asyncio.sleep(0.5)
        assert not attempt.done(), "the change did not wait for the one in progress"

        await other.commit()
        with pytest.raises(HTTPException) as refused:
            await attempt

    assert refused.value.status_code == 400
    assert refused.value.detail == LAST_ACTIVE_HUB_ADMINISTRATOR
