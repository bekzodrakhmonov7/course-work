import json
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.deps import get_current_user, get_db, get_now, get_two_step_sign_in, require_admin
from course_work.models import GlobalRole, User
from course_work.refused_access import AccessRefusal, Refused
from course_work.schemas import UserAdminUpdate, UserPublic
from course_work.security_events import EventType, ObjectType
from course_work.services.personal_data import personal_data, pseudonymise
from course_work.services.sessions import end_sessions_of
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

    name_changed = payload.full_name is not None and payload.full_name != user.full_name
    activity_changed = payload.is_active is not None and payload.is_active != user.is_active
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.is_active is not None:
        user.is_active = payload.is_active
        if not user.is_active:
            await forget_remembered_browsers(session, user)
            await end_sessions_of(session, user)
    if payload.role is not None and payload.role != user.role:
        await security_events.record(
            session,
            EventType.global_role_changed,
            actor=current_user,
            target=(ObjectType.user, user.id),
            details={"before": user.role, "after": payload.role},
        )
        user.role = payload.role
    if name_changed or activity_changed:
        await security_events.record(
            session,
            EventType.account_changed,
            actor=current_user,
            target=(ObjectType.user, user.id),
            details={"name_changed": name_changed, "active": user.is_active if activity_changed else None},
        )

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
    await two_step_sign_in.reset(user, by=current_user)


@router.get("/{user_id}/personal-data")
async def export_personal_data(
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    now: Callable[[], datetime] = Depends(get_now),
) -> Response:
    """The personal data the wiki holds about a person, as one JSON file to download (NFR-11): all of it for
    themselves; for a system administrator exporting another, all but their chat sessions and question records."""
    by_themselves = user_id == current_user.id
    if not by_themselves and current_user.role == GlobalRole.user:
        raise Refused(AccessRefusal.not_the_person, status.HTTP_403_FORBIDDEN, "Administrator access required")
    user = current_user if by_themselves else await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    data = await personal_data(session, user, now(), by_themselves=by_themselves)
    await security_events.record(
        session, EventType.personal_data_exported, actor=current_user, target=(ObjectType.user, user.id)
    )
    await session.commit()
    return Response(
        content=json.dumps(jsonable_encoder(data), ensure_ascii=False, indent=2).encode(),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="personal-data-{user_id}.json"'},
    )


@router.post("/{user_id}/pseudonymise", response_model=UserPublic)
async def pseudonymise_user(
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    """Replace another user's name and email by their pseudonym and deactivate them; what they wrote and asked is kept
    and names the pseudonym (NFR-11). Asked again, the pseudonym is the same."""
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    # As deactivating: a system administrator does not act against themselves.
    if user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="System administrators cannot pseudonymise themselves",
        )
    await pseudonymise(session, user)
    await security_events.record(
        session, EventType.account_pseudonymised, actor=current_user, target=(ObjectType.user, user.id)
    )
    await session.commit()
    await session.refresh(user)
    return user
