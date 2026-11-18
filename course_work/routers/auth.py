from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_current_user, get_db, get_password_resets
from course_work.models import User
from course_work.password_rule import check_password
from course_work.rate_limit import limiter
from course_work.schemas import PasswordChange, PasswordResetConfirm, PasswordResetRequest, Token, UserPublic
from course_work.security import create_access_token, hash_password, verify_password
from course_work.services.password_resets import PasswordResets

router = APIRouter(prefix="/auth", tags=["auth"])


class WrongCurrentPassword(Exception):
    """The password given as the current one, to change it, is not the signed-in user's."""

    def __init__(self) -> None:
        super().__init__("The current password is not correct")


@router.post("/token", response_model=Token)
@limiter.limit("5/minute")
async def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    session: AsyncSession = Depends(get_db),
) -> Token:
    user = await session.scalar(select(User).where(User.email == form_data.username.lower()))
    if user is None:
        # Timing-safe: run a dummy verify so response time is similar to existing-user path.
        # Prevents user enumeration via timing attacks.
        verify_password(form_data.password, "$argon2id$v=19$m=65536,t=3,p=4$" + "a" * 22 + "$" + "b" * 43)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is disabled")
    return Token(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserPublic)
async def read_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
async def change_own_password(
    request: Request,
    payload: PasswordChange,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    password_resets: PasswordResets = Depends(get_password_resets),
) -> Response:
    """Sets the signed-in user's password. Sessions already open, this one included, keep working.

    A reset link the user was emailed stops working: whoever holds it can no
    longer undo the change.
    """
    if not verify_password(payload.current_password, current_user.password_hash):
        raise WrongCurrentPassword()
    check_password(payload.new_password, email=current_user.email, name=current_user.full_name)

    current_user.password_hash = hash_password(payload.new_password)
    await password_resets.void_link_of(current_user)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/password-reset", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
async def request_password_reset(
    request: Request,
    payload: PasswordResetRequest,
    password_resets: PasswordResets = Depends(get_password_resets),
) -> Response:
    """Emails a reset link if the address is an active user's. The answer is the same whether or not it is."""
    await password_resets.request(email=payload.email)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/password-reset/confirm", response_model=Token)
@limiter.limit("5/minute")
async def reset_password(
    request: Request,
    payload: PasswordResetConfirm,
    password_resets: PasswordResets = Depends(get_password_resets),
) -> Token:
    """Open to whoever holds the token of the link. The answer is a session, as sign-in gives.

    Sessions already open keep working until they end on their own.
    """
    user = await password_resets.reset(token=payload.token, password=payload.password)
    return Token(access_token=create_access_token(user.id))
