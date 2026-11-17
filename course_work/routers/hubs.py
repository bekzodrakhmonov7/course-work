from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import HUB_READ_ROLES, get_current_user, get_db, get_hub_or_404, require_hub_access, require_hub_role, require_admin
from course_work.hub_administrators import has_active_hub_administrator
from course_work.models import Hub, HubMembership, HubRole, User
from course_work.schemas import HubCreate, HubMembershipAssign, HubMembershipPublic, HubPublic, MyHubRoleResponse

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
    hub_administrator = await session.get(User, payload.hub_administrator_id)
    if hub_administrator is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not hub_administrator.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A deactivated user cannot be named hub administrator.",
        )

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
    return {"role": membership.role, "global_role": current_user.role}


@router.post("/{hub_id}/members", response_model=HubMembershipPublic)
async def assign_hub_member(
    hub_id: UUID,
    payload: HubMembershipAssign,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> HubMembership:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    user = await session.get(User, payload.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    membership = await session.get(HubMembership, {"hub_id": hub_id, "user_id": payload.user_id})
    if membership is None:
        membership = HubMembership(hub_id=hub_id, user_id=payload.user_id)
        session.add(membership)
    elif (
        membership.role == HubRole.admin
        and payload.role != HubRole.admin
        and not await has_active_hub_administrator(session, hub_id, other_than=payload.user_id)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This is the hub's last active hub administrator. Name another hub administrator first.",
        )

    membership.role = payload.role
    await session.commit()
    await session.refresh(membership)
    return membership


@router.get("/{hub_id}/members", response_model=list[HubMembershipPublic])
async def list_hub_members(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[HubMembership]:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    result = await session.scalars(
        select(HubMembership)
        .where(HubMembership.hub_id == hub_id)
        .order_by(HubMembership.created_at.desc())
    )
    return list(result)
