from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.audit import add_audit_log
from course_work.deps import get_db, require_superuser
from course_work.models import Group, GroupMember, User
from course_work.schemas import (
    GroupCreate,
    GroupMemberAdd,
    GroupMemberPublic,
    GroupPublic,
    GroupUpdate,
)

router = APIRouter(prefix="/groups", tags=["groups"])


@router.post("", response_model=GroupPublic, status_code=status.HTTP_201_CREATED)
async def create_group(
    payload: GroupCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
) -> Group:
    existing = await session.scalar(select(Group).where(Group.name == payload.name))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Group name already exists"
        )

    group = Group(name=payload.name, description=payload.description)
    session.add(group)
    await session.flush()

    add_audit_log(
        session,
        action="group.created",
        actor_user_id=current_user.id,
        metadata={"group_id": str(group.id), "name": group.name},
    )
    await session.commit()
    await session.refresh(group)
    return group


@router.get("", response_model=list[GroupPublic])
async def list_groups(
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_superuser),
) -> list[Group]:
    result = await session.scalars(select(Group).order_by(Group.name.asc()))
    return list(result)


@router.get("/{group_id}", response_model=GroupPublic)
async def read_group(
    group_id: UUID,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_superuser),
) -> Group:
    group = await session.get(Group, group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Group not found"
        )
    return group


@router.patch("/{group_id}", response_model=GroupPublic)
async def update_group(
    group_id: UUID,
    payload: GroupUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
) -> Group:
    group = await session.get(Group, group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Group not found"
        )

    if payload.name is not None:
        existing = await session.scalar(
            select(Group).where(Group.name == payload.name, Group.id != group_id)
        )
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Group name already exists",
            )
        group.name = payload.name

    if payload.description is not None:
        group.description = payload.description

    add_audit_log(
        session,
        action="group.updated",
        actor_user_id=current_user.id,
        metadata={"group_id": str(group.id), "name": group.name},
    )
    await session.commit()
    await session.refresh(group)
    return group


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(
    group_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
) -> None:
    group = await session.get(Group, group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Group not found"
        )

    await session.delete(group)
    add_audit_log(
        session,
        action="group.deleted",
        actor_user_id=current_user.id,
        metadata={"group_id": str(group_id), "name": group.name},
    )
    await session.commit()


@router.get("/{group_id}/members", response_model=list[GroupMemberPublic])
async def list_group_members(
    group_id: UUID,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_superuser),
) -> list[GroupMember]:
    # verify group exists
    group = await session.get(Group, group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Group not found"
        )

    result = await session.scalars(
        select(GroupMember)
        .where(GroupMember.group_id == group_id)
        .order_by(GroupMember.created_at.desc())
    )
    return list(result)


@router.post(
    "/{group_id}/members",
    response_model=GroupMemberPublic,
    status_code=status.HTTP_201_CREATED,
)
async def add_group_member(
    group_id: UUID,
    payload: GroupMemberAdd,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
) -> GroupMember:
    # verify group exists
    group = await session.get(Group, group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Group not found"
        )

    # verify user exists
    user = await session.get(User, payload.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    # check if already member
    member = await session.get(
        GroupMember, {"group_id": group_id, "user_id": payload.user_id}
    )
    if member is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this group",
        )

    member = GroupMember(group_id=group_id, user_id=payload.user_id)
    session.add(member)

    add_audit_log(
        session,
        action="group.member_added",
        actor_user_id=current_user.id,
        metadata={"group_id": str(group_id), "user_id": str(payload.user_id)},
    )
    await session.commit()
    await session.refresh(member)
    return member


@router.delete("/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_group_member(
    group_id: UUID,
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
) -> None:
    # check group membership
    member = await session.get(GroupMember, {"group_id": group_id, "user_id": user_id})
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group membership not found",
        )

    await session.delete(member)

    add_audit_log(
        session,
        action="group.member_removed",
        actor_user_id=current_user.id,
        metadata={"group_id": str(group_id), "user_id": str(user_id)},
    )
    await session.commit()
