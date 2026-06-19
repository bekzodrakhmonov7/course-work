from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work.audit import add_audit_log
from course_work.deps import get_current_user, get_db, get_hub_or_404, require_hub_role
from course_work.models import Page, PageVersion, HubRole, User
from course_work.schemas import PageCreate, PagePublic, PageUpdate, PageVersionPublic

router = APIRouter(prefix="/hubs/{hub_id}/pages", tags=["pages"])


async def _get_hub_page(session: AsyncSession, hub_id: UUID, page_id: UUID) -> Page:
    page = await session.scalar(
        select(Page)
        .options(
            selectinload(Page.created_by),
            selectinload(Page.updated_by),
            selectinload(Page.attachments),
        )
        .where(Page.id == page_id, Page.hub_id == hub_id)
    )
    if page is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found")
    # Populate latest_version_number for the response (uses max(version_number) so the
    # badge stays correct even if the is_latest flag ever drifts).
    latest = await session.scalar(
        select(func.max(PageVersion.version_number)).where(PageVersion.page_id == page.id)
    )
    page.latest_version_number = int(latest or 0)
    return page


async def _is_descendant(session: AsyncSession, potential_descendant_id: UUID, current_page_id: UUID) -> bool:
    """Check if current_page_id is an ancestor of potential_descendant_id to prevent circular page hierarchies."""
    visited = set()
    curr_id = potential_descendant_id
    while curr_id is not None:
        if curr_id == current_page_id:
            return True
        if curr_id in visited:
            break
        visited.add(curr_id)
        parent = await session.scalar(select(Page.parent_id).where(Page.id == curr_id))
        curr_id = parent
    return False


@router.post("", response_model=PagePublic, status_code=status.HTTP_201_CREATED)
async def create_page(
    hub_id: UUID,
    payload: PageCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Page:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin, HubRole.editor})
    
    if payload.parent_id is not None:
        parent_page = await session.scalar(
            select(Page).where(Page.id == payload.parent_id, Page.hub_id == hub_id)
        )
        if parent_page is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent page not found in this hub")

    page = Page(
        hub_id=hub_id,
        parent_id=payload.parent_id,
        title=payload.title,
        content=payload.content,
        properties=payload.properties,
        created_by_id=current_user.id,
        updated_by_id=current_user.id,
    )
    session.add(page)
    await session.flush()
    session.add(
        PageVersion(
            page_id=page.id,
            version_number=1,
            title=page.title,
            content=page.content,
            properties=page.properties,
            created_by_id=current_user.id,
            is_latest=True,
        )
    )
    add_audit_log(
        session,
        action="page.created",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        page_id=page.id,
    )
    await session.commit()
    return await _get_hub_page(session, hub_id, page.id)


@router.get("", response_model=list[PagePublic])
async def list_pages(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Page]:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session,
        hub_id,
        current_user,
        {HubRole.admin, HubRole.editor, HubRole.viewer},
    )
    result = await session.scalars(
        select(Page)
        .options(
            selectinload(Page.created_by),
            selectinload(Page.updated_by),
            selectinload(Page.attachments),
        )
        .where(Page.hub_id == hub_id)
        .order_by(Page.updated_at.desc())
    )
    return list(result)


@router.get("/{page_id}", response_model=PagePublic)
async def read_page(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Page:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session,
        hub_id,
        current_user,
        {HubRole.admin, HubRole.editor, HubRole.viewer},
    )
    return await _get_hub_page(session, hub_id, page_id)


@router.patch("/{page_id}", response_model=PagePublic)
async def update_page(
    hub_id: UUID,
    page_id: UUID,
    payload: PageUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Page:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin, HubRole.editor})
    page = await _get_hub_page(session, hub_id, page_id)

    changed = False

    if payload.parent_id is not None:
        if payload.parent_id == page.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A page cannot be its own parent")
        parent_page = await session.scalar(
            select(Page).where(Page.id == payload.parent_id, Page.hub_id == hub_id)
        )
        if parent_page is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent page not found in this hub")
        if await _is_descendant(session, payload.parent_id, page.id):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot set a descendant page as parent")
        if payload.parent_id != page.parent_id:
            page.parent_id = payload.parent_id
            changed = True

    if payload.title is not None and payload.title != page.title:
        page.title = payload.title
        changed = True
    if payload.content is not None and payload.content != page.content:
        page.content = payload.content
        changed = True
    if payload.properties is not None and payload.properties != page.properties:
        page.properties = payload.properties
        changed = True

    if not changed:
        # No-op: don't touch updated_by/updated_at, don't write a version, don't audit.
        return await _get_hub_page(session, hub_id, page.id)

    page.updated_by_id = current_user.id

    current_version = await session.scalar(
        select(func.coalesce(func.max(PageVersion.version_number), 0)).where(PageVersion.page_id == page.id)
    )
    next_version_number = int(current_version or 0) + 1
    # Flip the previously-latest version to false in the same transaction as the new insert.
    await session.execute(
        update(PageVersion)
        .where(PageVersion.page_id == page.id, PageVersion.is_latest.is_(True))
        .values(is_latest=False)
    )
    session.add(
        PageVersion(
            page_id=page.id,
            version_number=next_version_number,
            title=page.title,
            content=page.content,
            properties=page.properties,
            created_by_id=current_user.id,
            is_latest=True,
        )
    )
    add_audit_log(
        session,
        action="page.updated",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        page_id=page.id,
        metadata={"version_number": next_version_number},
    )
    await session.commit()
    return await _get_hub_page(session, hub_id, page.id)
    await session.commit()
    return await _get_hub_page(session, hub_id, page.id)


@router.get("/{page_id}/versions", response_model=list[PageVersionPublic])
async def list_page_versions(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PageVersion]:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session,
        hub_id,
        current_user,
        {HubRole.admin, HubRole.editor, HubRole.viewer},
    )
    await _get_hub_page(session, hub_id, page_id)
    result = await session.scalars(
        select(PageVersion)
        .options(selectinload(PageVersion.created_by))
        .where(PageVersion.page_id == page_id)
        .order_by(PageVersion.version_number.desc())
    )
    return list(result)
