"""The one place that answers "does this hub have an active hub administrator?"."""

from uuid import UUID

from sqlalchemy import ColumnElement, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import HubMembership, HubRole, User


def active_hub_administrator_exists(hub_id) -> ColumnElement[bool]:
    """SQL condition: the hub has a member with the hub role `admin` who is not deactivated.

    `hub_id` is a hub's id or a column holding one (`Hub.id` inside a query over hubs).
    """
    return exists().where(
        HubMembership.hub_id == hub_id,
        HubMembership.role == HubRole.admin,
        HubMembership.user_id == User.id,
        User.is_active.is_(True),
    )


async def hub_has_active_hub_administrator(session: AsyncSession, hub_id: UUID) -> bool:
    return bool(await session.scalar(select(active_hub_administrator_exists(hub_id))))
