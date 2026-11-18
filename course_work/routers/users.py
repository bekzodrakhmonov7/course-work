from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_db, get_two_step_sign_in, require_admin
from course_work.models import User
from course_work.schemas import UserAdminUpdate, UserPublic
from course_work.services.two_step_sign_in import TwoStepSignIn, forget_remembered_browsers

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserPublic])
async def list_users(
    session: AsyncSession = Depends(get_db), _: User = Depends(require_admin)
) -> list[User]:
    return list(await session.scalars(select(User).order_by(User.created_at.desc())))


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
    # System administrators are peers: the only thing one may not do is act
    # against themselves. Naming your own current state is not a change.
    if user.id == current_user.id:
        if payload.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="System administrators cannot deactivate themselves",
            )
        if payload.role is not None and payload.role != user.role:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="System administrators cannot change their own global role",
            )

    changed_fields: list[str] = []
    if payload.full_name is not None:
        user.full_name = payload.full_name
        changed_fields.append("full_name")
    if payload.is_active is not None:
        user.is_active = payload.is_active
        if not user.is_active:
            await forget_remembered_browsers(session, user)
        changed_fields.append("is_active")
    if payload.role is not None and payload.role != user.role:
        user.role = payload.role
        changed_fields.append("role")

    await session.commit()
    await session.refresh(user)
    return user


@router.post("/{user_id}/authenticator/reset", status_code=status.HTTP_204_NO_CONTENT)
async def reset_authenticator(
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> None:
    """Reset another user's authenticator, for one who lost their device and their recovery codes.

    Their authenticator, recovery codes and remembered browsers are removed, and they are emailed.
    """
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="System administrators cannot reset their own authenticator",
        )
    await two_step_sign_in.reset(user, by=current_user.email)
