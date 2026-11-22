"""Hub administrators: whether a hub has an active one, who may be named one, and how a hub role is given."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, SQLColumnExpression, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.models import Hub, HubMembership, HubRole, User
from course_work.security_events import EventType, ObjectType

LAST_ACTIVE_HUB_ADMINISTRATOR = (
    "This is the hub's last active hub administrator. Name another hub administrator first."
)


async def lock_hub(session: AsyncSession, hub_id: UUID) -> None:
    """Hold the hub's row until the session's transaction ends, so that changes of its hub administrators happen one
    after another: one that would leave the hub without an active one sees any other committed first.

    The lock leaves the hub's key alone, so rows that point at the hub, its pages and its events, are written meanwhile.
    """
    await session.execute(select(Hub.id).where(Hub.id == hub_id).with_for_update(key_share=True))


def active_hub_administrator_exists(
    hub_id: UUID | SQLColumnExpression[UUID], *, other_than: UUID | None = None
) -> ColumnElement[bool]:
    """SQL condition: the hub has a member with the hub role `admin` who is not deactivated.

    `hub_id` is one hub's id, or the column `Hub.id` inside a query over hubs.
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


async def get_user_to_name_hub_administrator(session: AsyncSession, user_id: UUID) -> User:
    """The user about to be named hub administrator: 404 for an unknown user, 400 for a deactivated one."""
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A deactivated user cannot be named hub administrator.",
        )
    return user


async def get_user_to_add_by_email(session: AsyncSession, email: str) -> User:
    """The user a hub administrator adds by exact email address: 404 when no user has it, 400 for a deactivated user.

    The address is compared as signing in compares it: lower-cased against the stored one.
    """
    user = await session.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No user has this email address.")
    return _not_deactivated(user)


async def get_user_to_add(session: AsyncSession, user_id: UUID) -> User:
    """The user a hub administrator gives a hub role by user id: 404 for an unknown user, 400 for a deactivated one."""
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return _not_deactivated(user)


def _not_deactivated(user: User) -> User:
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="A deactivated user cannot be added to a hub."
        )
    return user


async def give_hub_role(session: AsyncSession, hub_id: UUID, user_id: UUID, role: HubRole, *, by: User) -> HubMembership:
    """Make the user a member of the hub with this hub role, or change the hub role they have: a security event of
    `by`, a hub administrator of the hub.

    Refused with 400 when it would take the role from the hub's last active hub administrator.
    The caller has checked that the hub and the user exist and that the request is allowed.
    """
    return await _give_hub_role(session, hub_id, user_id, role, by=by, by_system_administrator=False)


async def make_hub_administrator(session: AsyncSession, hub_id: UUID, user_id: UUID, *, by: User) -> HubMembership:
    """Make the user a hub administrator of the hub: a security event of `by`, a system administrator, who need not
    be a member. The caller has checked that the hub and the user exist and that the request is allowed."""
    return await _give_hub_role(session, hub_id, user_id, HubRole.admin, by=by, by_system_administrator=True)


async def _give_hub_role(
    session: AsyncSession, hub_id: UUID, user_id: UUID, role: HubRole, *, by: User, by_system_administrator: bool
) -> HubMembership:
    await lock_hub(session, hub_id)
    membership = await session.get(HubMembership, {"hub_id": hub_id, "user_id": user_id}, populate_existing=True)
    before = membership and membership.role
    if membership is None:
        membership = HubMembership(hub_id=hub_id, user_id=user_id)
        session.add(membership)
    elif (
        membership.role == HubRole.admin
        and role != HubRole.admin
        and not await has_active_hub_administrator(session, hub_id, other_than=user_id)
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=LAST_ACTIVE_HUB_ADMINISTRATOR)
    membership.role = role
    membership.granted_by = by.id
    await security_events.record(
        session,
        EventType.hub_role_given,
        actor=by,
        target=(ObjectType.user, user_id),
        hub=hub_id,
        details={"role": role, "before": before, "by_system_administrator": by_system_administrator},
    )
    await session.commit()
    await session.refresh(membership)
    return membership


async def remove_member(session: AsyncSession, hub_id: UUID, user_id: UUID, *, by: User) -> None:
    """End the user's membership of the hub, a security event of `by`. Nothing else of theirs is touched.

    404 when the user is not a member; 400 for the hub's last active hub administrator.
    A deactivated hub administrator is not an active one, so they can always be removed.
    The caller has checked that the hub exists and that the request is allowed.
    """
    await lock_hub(session, hub_id)
    membership = await session.get(HubMembership, {"hub_id": hub_id, "user_id": user_id}, populate_existing=True)
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
    if membership.role == HubRole.admin and not await has_active_hub_administrator(
        session, hub_id, other_than=user_id
    ):
        user = await session.get(User, user_id)
        if user is not None and user.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=LAST_ACTIVE_HUB_ADMINISTRATOR)
    await session.delete(membership)
    await security_events.record(
        session,
        EventType.member_removed,
        actor=by,
        target=(ObjectType.user, user_id),
        hub=hub_id,
        details={"role": membership.role},
    )
    await session.commit()
