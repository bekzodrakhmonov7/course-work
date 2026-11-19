"""HTTP routes for pages: who may do what, and nothing else.

The rules about pages live in `course_work.services.pages`; a refusal raised
there (`PageError`) is turned into 404 or 400 by the handler in `create_app`.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.archived_hubs import require_to_change
from course_work.deps import (
    HUB_READ_ROLES,
    get_current_user,
    get_db,
    get_hub_or_404,
    get_pages,
    require_hub_role,
)
from course_work.disposing_of_pages import require_to_dispose_of
from course_work.models import HubRole, Page, PageVersion, User
from course_work.schemas import PageCreate, PagePublic, PageUpdate, PageVersionPublic
from course_work.services.pages import Pages

router = APIRouter(prefix="/hubs/{hub_id}/pages", tags=["pages"])


async def _require(session: AsyncSession, hub_id: UUID, user: User, roles: set[HubRole]) -> HubRole:
    await get_hub_or_404(session, hub_id)
    return (await require_hub_role(session, hub_id, user, roles)).role


@router.post("", response_model=PagePublic, status_code=status.HTTP_201_CREATED)
async def create_page(
    hub_id: UUID,
    payload: PageCreate,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> Page:
    await require_to_change(session, hub_id, current_user)
    return await pages.create(hub_id, current_user, payload.title, payload.content, payload.parent_id)


@router.get("", response_model=list[PagePublic])
async def list_pages(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> list[Page] | list[PagePublic]:
    # A viewer is served pages at their current version, editors and hub administrators at their newest (docs/adr/0005).
    if await _require(session, hub_id, current_user, HUB_READ_ROLES) == HubRole.viewer:
        return [PagePublic.of_current(current) for current in await pages.current_of_hub(hub_id)]
    return await pages.of_hub(hub_id)


@router.get("/{page_id}", response_model=PagePublic)
async def read_page(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> Page | PagePublic:
    if await _require(session, hub_id, current_user, HUB_READ_ROLES) == HubRole.viewer:
        return PagePublic.of_current(await pages.current(hub_id, page_id))
    return await pages.get(hub_id, page_id)


@router.patch("/{page_id}", response_model=PagePublic)
async def update_page(
    hub_id: UUID,
    page_id: UUID,
    payload: PageUpdate,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> Page:
    # A parent_id that was sent, null included, is a move (null: to the top of
    # the hub), which not every editor may make. The move goes first: if it is
    # refused, nothing is saved.
    if "parent_id" in payload.model_fields_set:
        await require_to_dispose_of(session, pages, hub_id, page_id, current_user)
        await pages.move(hub_id, page_id, payload.parent_id)
    else:
        await require_to_change(session, hub_id, current_user)
    return await pages.save(hub_id, page_id, current_user, payload.title, payload.content)


@router.get("/{page_id}/versions", response_model=list[PageVersionPublic])
async def list_page_versions(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> list[PageVersion] | list[PageVersionPublic]:
    if await _require(session, hub_id, current_user, HUB_READ_ROLES) != HubRole.viewer:
        return await pages.versions(hub_id, page_id)
    # A viewer lists the versions that have been current, the current one as the latest they can see.
    current = await pages.current(hub_id, page_id)
    return [
        PageVersionPublic.model_validate(version).model_copy(update={"is_latest": version.id == current.version.id})
        for version in await pages.versions(hub_id, page_id, been_current_only=True)
    ]


@router.post("/{page_id}/versions/{version_id}/restore", response_model=PagePublic)
async def restore_page_version(
    hub_id: UUID,
    page_id: UUID,
    version_id: UUID,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> Page:
    await require_to_change(session, hub_id, current_user)
    return await pages.restore(hub_id, page_id, version_id, current_user)


@router.delete("/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_page(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> None:
    membership = await require_to_dispose_of(session, pages, hub_id, page_id, current_user)
    await pages.delete(hub_id, page_id, current_user, by_hub_administrator=membership.role == HubRole.admin)
