"""HTTP routes for the deleted pages of a hub.

Who may list, read and restore is asked of `course_work.hub_access`; the rules about
deleted pages live in `course_work.services.pages`.
"""

from uuid import UUID

from fastapi import APIRouter, Depends

from course_work.deps import get_hub_access, get_pages
from course_work.hub_access import HubAccess
from course_work.models import Page
from course_work.schemas import DeletedPagePublic, DeletedPageRead, PagePublic
from course_work.services.pages import Pages

router = APIRouter(prefix="/hubs/{hub_id}/deleted-pages", tags=["deleted pages"])


@router.get("", response_model=list[DeletedPagePublic])
async def list_deleted_pages(
    hub_id: UUID,
    pages: Pages = Depends(get_pages),
    hub_access: HubAccess = Depends(get_hub_access),
) -> list[DeletedPagePublic]:
    access = await hub_access.list_deleted(hub_id)
    return [DeletedPagePublic.of(deleted) for deleted in await pages.deleted(hub_id, access.may_restore)]


@router.get("/{page_id}", response_model=DeletedPageRead)
async def read_deleted_page(
    hub_id: UUID,
    page_id: UUID,
    pages: Pages = Depends(get_pages),
    hub_access: HubAccess = Depends(get_hub_access),
) -> DeletedPageRead:
    access = await hub_access.read_deleted(hub_id, page_id)
    return DeletedPageRead.of_tree(await pages.read_deleted(hub_id, page_id), access.may_restore)


@router.post("/{page_id}/restore", response_model=PagePublic)
async def restore_deleted_page(
    hub_id: UUID,
    page_id: UUID,
    pages: Pages = Depends(get_pages),
    hub_access: HubAccess = Depends(get_hub_access),
) -> Page:
    await hub_access.restore_deleted(hub_id, page_id)
    return await pages.restore_deleted(hub_id, page_id)
