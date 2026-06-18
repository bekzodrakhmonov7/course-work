from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.audit import add_audit_log
from course_work.deps import get_current_user, get_db, get_hub_or_404, require_hub_role, require_superuser
from course_work.models import Group, GroupMember, Hub, HubGroupPermission, HubMembership, HubRole, User
from course_work.schemas import HubCreate, HubGroupPermissionAssign, HubGroupPermissionPublic, HubMembershipAssign, HubMembershipPublic, HubPublic

router = APIRouter(prefix="/hubs", tags=["hubs"])


@router.post("", response_model=HubPublic, status_code=status.HTTP_201_CREATED)
async def create_hub(
    payload: HubCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
) -> Hub:
    hub = Hub(name=payload.name, description=payload.description)
    session.add(hub)
    await session.flush()
    session.add(HubMembership(hub_id=hub.id, user_id=current_user.id, role=HubRole.admin))
    add_audit_log(
        session,
        action="hub.created",
        actor_user_id=current_user.id,
        hub_id=hub.id,
    )
    await session.commit()
    await session.refresh(hub)
    return hub


@router.get("", response_model=list[HubPublic])
async def list_hubs(
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Hub]:
    if current_user.is_superuser:
        result = await session.scalars(select(Hub).order_by(Hub.created_at.desc()))
    else:
        # Query hubs where the user has a direct membership OR belongs to a group with permission
        query = (
            select(Hub)
            .outerjoin(HubMembership, HubMembership.hub_id == Hub.id)
            .outerjoin(HubGroupPermission, HubGroupPermission.hub_id == Hub.id)
            .outerjoin(GroupMember, GroupMember.group_id == HubGroupPermission.group_id)
            .where(
                or_(
                    HubMembership.user_id == current_user.id,
                    GroupMember.user_id == current_user.id
                )
            )
            .distinct()
            .order_by(Hub.created_at.desc())
        )
        result = await session.scalars(query)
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
        {HubRole.admin, HubRole.editor, HubRole.viewer},
    )
    return hub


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

    membership.role = payload.role
    membership.assigned_by_id = current_user.id
    add_audit_log(
        session,
        action="hub.member_assigned",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        metadata={"user_id": str(payload.user_id), "role": payload.role.value},
    )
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


@router.get("/{hub_id}/group-permissions", response_model=list[HubGroupPermissionPublic])
async def list_hub_group_permissions(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[HubGroupPermission]:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    result = await session.scalars(
        select(HubGroupPermission)
        .where(HubGroupPermission.hub_id == hub_id)
        .order_by(HubGroupPermission.created_at.desc())
    )
    return list(result)


@router.post("/{hub_id}/group-permissions", response_model=HubGroupPermissionPublic)
async def assign_hub_group_permission(
    hub_id: UUID,
    payload: HubGroupPermissionAssign,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> HubGroupPermission:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    
    group = await session.get(Group, payload.group_id)
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Group not found")

    permission = await session.get(HubGroupPermission, {"hub_id": hub_id, "group_id": payload.group_id})
    if permission is None:
        permission = HubGroupPermission(hub_id=hub_id, group_id=payload.group_id)
        session.add(permission)

    permission.role = payload.role
    
    add_audit_log(
        session,
        action="hub.group_permission_assigned",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        metadata={"group_id": str(payload.group_id), "role": payload.role.value},
    )
    await session.commit()
    await session.refresh(permission)
    return permission


@router.delete("/{hub_id}/group-permissions/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_hub_group_permission(
    hub_id: UUID,
    group_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    
    permission = await session.get(HubGroupPermission, {"hub_id": hub_id, "group_id": group_id})
    if permission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Group permission not found")

    await session.delete(permission)
    
    add_audit_log(
        session,
        action="hub.group_permission_removed",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        metadata={"group_id": str(group_id)},
    )
    await session.commit()
