"""HTTP routes for pages: who may do what, and nothing else.

The rules about pages live in `course_work.services.pages`; a refusal raised
there (`PageError`) is turned into 404 or 400 by the handler in `create_app`.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, status

from course_work.deps import get_current_user, get_hub_access, get_pages
from course_work.hub_access import HubAccess
from course_work.models import Page, PageVersion, User
from course_work.schemas import PageCreate, PagePublic, PageUpdate, PageVersionPublic
from course_work.services.pages import Pages

router = APIRouter(prefix="/hubs/{hub_id}/pages", tags=["pages"])


@router.post("", response_model=PagePublic, status_code=status.HTTP_201_CREATED)
async def create_page(
    hub_id: UUID,
    payload: PageCreate,
    hub_access: HubAccess = Depends(get_hub_access),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> Page:
    await hub_access.change(hub_id)
    return await pages.create(hub_id, current_user, payload.title, payload.content, payload.parent_id)


@router.get("", response_model=list[PagePublic])
async def list_pages(
    hub_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
    pages: Pages = Depends(get_pages),
) -> list[Page]:
    await hub_access.read(hub_id)
    return await pages.of_hub(hub_id)


@router.get("/{page_id}", response_model=PagePublic)
async def read_page(
    hub_id: UUID,
    page_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
    pages: Pages = Depends(get_pages),
) -> Page:
    await hub_access.read(hub_id)
    return await pages.get(hub_id, page_id)


@router.patch("/{page_id}", response_model=PagePublic)
async def update_page(
    hub_id: UUID,
    page_id: UUID,
    payload: PageUpdate,
    hub_access: HubAccess = Depends(get_hub_access),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> Page:
    # A parent_id that was sent, null included, is a move (null: to the top of
    # the hub), which not every editor may make. The move goes first: if it is
    # refused, nothing is saved.
    if "parent_id" in payload.model_fields_set:
        await hub_access.dispose_of(hub_id, page_id)
        await pages.move(hub_id, page_id, payload.parent_id)
    else:
        await hub_access.change(hub_id)
    return await pages.save(hub_id, page_id, current_user, payload.title, payload.content)


@router.get("/{page_id}/versions", response_model=list[PageVersionPublic])
async def list_page_versions(
    hub_id: UUID,
    page_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
    pages: Pages = Depends(get_pages),
) -> list[PageVersion]:
    await hub_access.read(hub_id)
    return await pages.versions(hub_id, page_id)


@router.post("/{page_id}/versions/{version_id}/restore", response_model=PagePublic)
async def restore_page_version(
    hub_id: UUID,
    page_id: UUID,
    version_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> Page:
    await hub_access.change(hub_id)
    return await pages.restore(hub_id, page_id, version_id, current_user)


@router.delete("/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_page(
    hub_id: UUID,
    page_id: UUID,
    hub_access: HubAccess = Depends(get_hub_access),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> None:
    disposing = await hub_access.dispose_of(hub_id, page_id)
    await pages.delete(hub_id, page_id, current_user, by_hub_administrator=disposing.is_hub_administrator)
