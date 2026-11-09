from collections.abc import AsyncIterator, Callable
from typing import Any
from uuid import UUID

import jwt
from fastapi import BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.database import get_session
from course_work.models import GlobalRole, Hub, HubMembership, HubRole, User
from course_work.security import decode_access_token
from course_work.services.attachments import Attachments
from course_work.services.pages import Pages
from course_work.services.search_index import SearchIndex
from course_work.services.storage import get_storage_service

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

HUB_READ_ROLES = {HubRole.admin, HubRole.editor, HubRole.viewer}
HUB_WRITE_ROLES = {HubRole.admin, HubRole.editor}


async def get_db() -> AsyncIterator[AsyncSession]:
    async for session in get_session():
        yield session


def get_search_index(request: Request) -> SearchIndex:
    """The application's search index (built in `create_app`); tests override this."""
    return request.app.state.search_index


def get_storage() -> Callable[[], Any]:
    """How to reach attachment storage; tests override this.

    A lookup rather than the storage itself, so a request that touches no bytes
    works where storage is not configured.
    """
    return get_storage_service


def get_attachments(
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db),
    search_index: SearchIndex = Depends(get_search_index),
    storage: Callable[[], Any] = Depends(get_storage),
) -> Attachments:
    """The attachments, for this request: its session, and its background tasks for follow-up work."""
    return Attachments(
        session, search_index=search_index, storage=storage, defer=background_tasks.add_task
    )


def get_pages(
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db),
    search_index: SearchIndex = Depends(get_search_index),
    attachments: Attachments = Depends(get_attachments),
) -> Pages:
    """The pages, for this request: its session, and its background tasks for follow-up work."""
    return Pages(
        session, search_index=search_index, attachments=attachments, defer=background_tasks.add_task
    )


async def get_current_user(
    token: str = Depends(oauth2_scheme), session: AsyncSession = Depends(get_db)
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        user_id = UUID(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise credentials_error from None

    user = await session.get(User, user_id)
    if user is None:
        raise credentials_error

    if not user.is_active:
        raise credentials_error
    return user


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Require admin or superadmin (both have the same permissions)."""
    if current_user.role == GlobalRole.user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required")
    return current_user


async def require_superadmin(current_user: User = Depends(get_current_user)) -> User:
    """Require superadmin (the only role that can promote/demote other users)."""
    if current_user.role != GlobalRole.superadmin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Superadmin access required")
    return current_user


async def get_hub_or_404(session: AsyncSession, hub_id: UUID) -> Hub:
    hub = await session.get(Hub, hub_id)
    if hub is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hub not found")
    return hub


async def get_hub_membership(
    session: AsyncSession, hub_id: UUID, user_id: UUID
) -> HubMembership | None:
    return await session.scalar(
        select(HubMembership).where(
            HubMembership.hub_id == hub_id,
            HubMembership.user_id == user_id,
        )
    )


async def require_hub_access(session: AsyncSession, hub_id: UUID, user: User) -> HubMembership | None:
    if user.role != GlobalRole.user:
        return None

    membership = await get_hub_membership(session, hub_id, user.id)
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hub access required")
    return membership


async def require_hub_role(
    session: AsyncSession,
    hub_id: UUID,
    user: User,
    allowed_roles: set[HubRole],
) -> HubMembership | None:
    if user.role != GlobalRole.user:
        return None
    membership = await require_hub_access(session, hub_id, user)
    if membership is None or membership.role not in allowed_roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient hub role")
    return membership


async def get_accessible_hub_ids(session: AsyncSession, user: User) -> list[UUID]:
    """Return all hub IDs the user can read (the hubs a search on their behalf may look in)."""
    if user.role != GlobalRole.user:
        result = await session.scalars(select(Hub.id))
        return list(result)

    direct = await session.scalars(
        select(HubMembership.hub_id).where(HubMembership.user_id == user.id)
    )
    return list(direct)
