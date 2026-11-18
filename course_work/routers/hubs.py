import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import HUB_READ_ROLES, get_current_user, get_db, get_hub_or_404, require_hub_access, require_hub_role, require_admin
from course_work.hub_administrators import (
    get_user_to_add_by_email,
    get_user_to_name_hub_administrator,
    give_hub_role,
    remove_member,
)
from course_work.models import Hub, HubMembership, HubRole, User
from course_work.schemas import HubCreate, HubMemberPublic, HubMembershipAssign, HubPublic, MyHubRoleResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/hubs", tags=["hubs"])


@router.post("", response_model=HubPublic, status_code=status.HTTP_201_CREATED)
async def create_hub(
    payload: HubCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> Hub:
    """Create a hub together with its first hub administrator.

    The creator becomes a member only by naming themselves.
    """
    hub_administrator = await get_user_to_name_hub_administrator(session, payload.hub_administrator_id)

    hub = Hub(name=payload.name, description=payload.description)
    session.add(hub)
    await session.flush()
    session.add(HubMembership(hub_id=hub.id, user_id=hub_administrator.id, role=HubRole.admin))
    await session.commit()
    await session.refresh(hub)
    return hub


@router.get("", response_model=list[HubPublic])
async def list_hubs(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Hub]:
    """The hubs the caller is a member of, whatever their global role."""
    result = await session.scalars(
        select(Hub)
        .join(HubMembership, HubMembership.hub_id == Hub.id)
        .where(HubMembership.user_id == current_user.id)
        .order_by(Hub.created_at.desc())
    )
    return list(result)


@router.get("/{hub_id}", response_model=HubPublic)
async def read_hub(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Hub:
    hub = await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session,
        hub_id,
        current_user,
        HUB_READ_ROLES,
    )
    return hub


@router.get("/{hub_id}/my-role", response_model=MyHubRoleResponse)
async def my_hub_role(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    await get_hub_or_404(session, hub_id)
    membership = await require_hub_access(session, hub_id, current_user)
    return {"role": membership.role}


@router.post("/{hub_id}/members", response_model=HubMemberPublic)
async def assign_hub_member(
    hub_id: UUID,
    payload: HubMembershipAssign,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> HubMemberPublic:
    """Give a hub role to a user: a new member by exact email address, or anyone by user id.

    A hub administrator needs no list of users to add a member (ADR 0008).
    """
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    if payload.email is not None:
        user = await get_user_to_add_by_email(session, payload.email)
    else:
        user = await session.get(User, payload.user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return HubMemberPublic.of(await give_hub_role(session, hub_id, user.id, payload.role), user)


@router.delete("/{hub_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_hub_member(
    hub_id: UUID,
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    """Remove a member from the hub, the caller themselves included: the access ends, nothing is erased."""
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    remover_id = current_user.id  # read before the commit expires the loaded user
    await remove_member(session, hub_id, user_id)
    # A warning, as the start of a lockout is: the application sets up no logging, so INFO is never written.
    logger.warning("Member removed: user %s from hub %s by user %s", user_id, hub_id, remover_id)


@router.get("/{hub_id}/members", response_model=list[HubMemberPublic])
async def list_hub_members(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[HubMemberPublic]:
    """The hub's members with their names and email addresses, for its hub administrators."""
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    rows = await session.execute(
        select(HubMembership, User)
        .join(User, User.id == HubMembership.user_id)
        .where(HubMembership.hub_id == hub_id)
        .order_by(HubMembership.created_at.desc())
    )
    return [HubMemberPublic.of(membership, user) for membership, user in rows]
