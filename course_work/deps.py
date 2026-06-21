from collections.abc import AsyncIterator
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.database import get_session
from course_work.models import GroupMember, Hub, HubGroupPermission, HubMembership, HubRole, User
from course_work.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")


async def get_db() -> AsyncIterator[AsyncSession]:
    async for session in get_session():
        yield session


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
        email = payload.get("email")
        app_metadata = payload.get("app_metadata", {})
        
        # Check if user is designated as admin in Supabase app_metadata
        is_admin_in_token = (
            app_metadata.get("role") == "admin"
            or app_metadata.get("is_admin") is True
            or app_metadata.get("is_superuser") is True
        )
        has_admin_claims = (
            "role" in app_metadata
            or "is_admin" in app_metadata
            or "is_superuser" in app_metadata
        )
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise credentials_error from None

    user = await session.get(User, user_id)
    
    if user is None:
        if not email:
            raise credentials_error
        
        # Determine if this is the first user in the database (bootstrap admin)
        from sqlalchemy import func
        user_count = await session.scalar(select(func.count(User.id)))
        is_first_user = (user_count == 0)
        
        user = User(
            id=user_id,
            email=email.lower(),
            password_hash="",  # Password is delegated to Supabase
            full_name=payload.get("user_metadata", {}).get("full_name") or email.split("@")[0],
            is_active=True,
            is_superuser=is_admin_in_token or is_first_user,
        )
        session.add(user)
        
        if is_first_user:
            await session.flush()
            from course_work.bootstrap import bootstrap_starter_hub
            await bootstrap_starter_hub(session, user)

        await session.commit()
        await session.refresh(user)
    else:
        # Sync role from Supabase token if changed and token contains admin claims
        if has_admin_claims and is_admin_in_token != user.is_superuser:
            user.is_superuser = is_admin_in_token
            await session.commit()

    if not user.is_active:
        raise credentials_error
    return user


async def require_superuser(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_superuser:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required")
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
    if user.is_superuser:
        return None
    
    # 1. Check direct membership
    membership = await get_hub_membership(session, hub_id, user.id)
    
    # Get group permissions
    group_roles = await session.scalars(
        select(HubGroupPermission.role)
        .join(GroupMember, GroupMember.group_id == HubGroupPermission.group_id)
        .where(HubGroupPermission.hub_id == hub_id, GroupMember.user_id == user.id)
    )
    group_roles_list = list(group_roles)
    
    if membership is None and not group_roles_list:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hub access required")
        
    # Combine direct and group roles to find the highest privilege
    roles = []
    if membership is not None:
        roles.append(membership.role)
    roles.extend(group_roles_list)
    
    ROLE_PRECEDENCE = {
        HubRole.viewer: 1,
        HubRole.editor: 2,
        HubRole.admin: 3,
    }
    max_role = max(roles, key=lambda r: ROLE_PRECEDENCE.get(r, 0))
    
    if membership is not None and membership.role == max_role:
        return membership
        
    return HubMembership(hub_id=hub_id, user_id=user.id, role=max_role)


async def require_hub_role(
    session: AsyncSession,
    hub_id: UUID,
    user: User,
    allowed_roles: set[HubRole],
) -> HubMembership | None:
    if user.is_superuser:
        return None
    membership = await require_hub_access(session, hub_id, user)
    if membership is None or membership.role not in allowed_roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient hub role")
    return membership


async def get_accessible_hub_ids(session: AsyncSession, user: User) -> list[UUID]:
    """Return all hub IDs the user can access (for RAG retriever RBAC)."""
    if user.is_superuser:
        result = await session.scalars(select(Hub.id))
        return list(result)

    direct = await session.scalars(
        select(HubMembership.hub_id).where(HubMembership.user_id == user.id)
    )
    via_group = await session.scalars(
        select(HubGroupPermission.hub_id)
        .join(GroupMember, GroupMember.group_id == HubGroupPermission.group_id)
        .where(GroupMember.user_id == user.id)
    )
    return list(set(direct) | set(via_group))
