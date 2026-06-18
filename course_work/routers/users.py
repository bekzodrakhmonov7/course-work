from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.audit import add_audit_log
from course_work.deps import get_db, require_superuser
from course_work.models import User
from course_work.schemas import UserAdminCreate, UserAdminUpdate, UserPublic
from course_work.security import hash_password

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserPublic])
async def list_users(
    session: AsyncSession = Depends(get_db), _: User = Depends(require_superuser)
) -> list[User]:
    return list(await session.scalars(select(User).order_by(User.created_at.desc())))


@router.post("", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserAdminCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
) -> User:
    existing_user = await session.scalar(select(User).where(User.email == payload.email.lower()))
    if existing_user is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        is_active=payload.is_active,
        is_superuser=payload.is_superuser,
    )
    session.add(user)
    await session.flush()
    add_audit_log(
        session,
        action="user.created",
        actor_user_id=current_user.id,
        metadata={"user_id": str(user.id), "email": user.email},
    )
    await session.commit()
    await session.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserPublic)
async def update_user(
    user_id: UUID,
    payload: UserAdminUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_superuser),
) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == current_user.id and payload.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Administrators cannot disable themselves")

    changed_fields: list[str] = []
    if payload.full_name is not None:
        user.full_name = payload.full_name
        changed_fields.append("full_name")
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changed_fields.append("is_active")
    if payload.is_superuser is not None:
        user.is_superuser = payload.is_superuser
        changed_fields.append("is_superuser")

    add_audit_log(
        session,
        action="user.updated",
        actor_user_id=current_user.id,
        metadata={"user_id": str(user.id), "changed_fields": changed_fields},
    )
    await session.commit()
    await session.refresh(user)
    return user
