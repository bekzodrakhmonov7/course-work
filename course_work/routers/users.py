from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_db, require_admin, require_superadmin
from course_work.models import GlobalRole, User
from course_work.schemas import UserAdminCreate, UserAdminUpdate, UserPublic
from course_work.security import hash_password

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserPublic])
async def list_users(
    session: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> list[User]:
    return list(await session.scalars(select(User).order_by(User.created_at.desc())))


@router.post("", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserAdminCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    # Only superadmin can create users with elevated roles
    if payload.role != GlobalRole.user and current_user.role != GlobalRole.superadmin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only superadmin can assign elevated roles")

    existing_user = await session.scalar(select(User).where(User.email == payload.email.lower()))
    if existing_user is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        is_active=payload.is_active,
        role=payload.role,
    )
    session.add(user)
    await session.flush()
    await session.commit()
    await session.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserPublic)
async def update_user(
    user_id: UUID,
    payload: UserAdminUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == current_user.id and payload.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Administrators cannot disable themselves")

    # Superadmin protection: cannot be demoted or disabled by anyone
    if user.role == GlobalRole.superadmin:
        if payload.role is not None and payload.role != GlobalRole.superadmin:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot demote superadmin")
        if payload.is_active is False:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot disable superadmin")

    # Admin mutual protection: an admin (non-superadmin) cannot disable or
    # demote another admin — only superadmin can.
    if user.role == GlobalRole.admin and current_user.role == GlobalRole.admin:
        if payload.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only superadmin can disable another admin",
            )
        if payload.role is not None and payload.role != GlobalRole.admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only superadmin can modify another admin's role",
            )

    # Role changes require superadmin
    if payload.role is not None and payload.role != user.role:
        if current_user.role != GlobalRole.superadmin:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only superadmin can change roles")

    changed_fields: list[str] = []
    if payload.full_name is not None:
        user.full_name = payload.full_name
        changed_fields.append("full_name")
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changed_fields.append("is_active")
    if payload.role is not None and payload.role != user.role:
        user.role = payload.role
        changed_fields.append("role")

    await session.commit()
    await session.refresh(user)
    return user
