"""The one place that answers "does this hub have an active hub administrator?"."""

from uuid import UUID

from sqlalchemy import ColumnElement, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import HubMembership, HubRole, User


def active_hub_administrator_exists(hub_id, *, other_than: UUID | None = None) -> ColumnElement[bool]:
    """SQL condition: the hub has a member with the hub role `admin` who is not deactivated.

    `hub_id` is a hub's id or a column holding one (`Hub.id` inside a query over hubs).
    With `other_than`, that user does not count.
    """
    condition = exists().where(
        HubMembership.hub_id == hub_id,
        HubMembership.role == HubRole.admin,
        HubMembership.user_id == User.id,
        User.is_active.is_(True),
    )
    if other_than is not None:
        condition = condition.where(HubMembership.user_id != other_than)
    return condition


async def has_active_hub_administrator(
    session: AsyncSession, hub_id: UUID, *, other_than: UUID | None = None
) -> bool:
    """Whether the hub has a hub administrator who is not deactivated, optionally one besides the user `other_than`."""
    return bool(await session.scalar(select(active_hub_administrator_exists(hub_id, other_than=other_than))))
