from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.bootstrap import bootstrap_starter_hub
from course_work.config import get_settings
from course_work.deps import get_current_user, get_db, get_pages
from course_work.models import GlobalRole, User
from course_work.password_rule import check_password
from course_work.rate_limit import limiter
from course_work.schemas import PasswordChange, Token, UserCreate, UserPublic
from course_work.security import create_access_token, hash_password, verify_password
from course_work.services.pages import Pages

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/hour")
async def register_user(
    request: Request,
    payload: UserCreate,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
) -> User:
    existing_user = await session.scalar(select(User).where(User.email == payload.email.lower()))
    if existing_user is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    user_count = await session.scalar(select(func.count(User.id)))
    is_first = (user_count == 0)
    if user_count and not get_settings().allow_public_registration:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Public registration is disabled")

    check_password(payload.password, email=payload.email, name=payload.full_name)

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role=GlobalRole.admin if is_first else GlobalRole.user,
    )
    session.add(user)

    if is_first:
        await session.flush()
        await bootstrap_starter_hub(session, user, pages)

    await session.commit()
    await session.refresh(user)
    return user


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
) -> Response:
    """Sets the signed-in user's password. Sessions already open, this one included, keep working."""
    if not verify_password(payload.current_password, current_user.password_hash):
        # Not 401: that status tells the client its session has ended, and this session is fine.
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "The current password is not correct", "code": "wrong_current_password"},
        )
    check_password(payload.new_password, email=current_user.email, name=current_user.full_name)

    current_user.password_hash = hash_password(payload.new_password)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
