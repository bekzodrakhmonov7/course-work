"""HTTP routes for the deleted pages of a hub: who may do what, and nothing else.

Who may list, read and restore is decided in `course_work.deleted_pages`; the rules about
deleted pages live in `course_work.services.pages`.
"""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deleted_pages import may_restore, require_to_list, require_to_read, require_to_restore
from course_work.deps import get_current_user, get_db, get_pages
from course_work.models import Page, User
from course_work.schemas import DeletedPagePublic, DeletedPageRead, PagePublic
from course_work.services.pages import Pages

router = APIRouter(prefix="/hubs/{hub_id}/deleted-pages", tags=["deleted pages"])


@router.get("", response_model=list[DeletedPagePublic])
async def list_deleted_pages(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> list[DeletedPagePublic]:
    membership = await require_to_list(session, hub_id, current_user)
    return [
        DeletedPagePublic.of(deleted)
        for deleted in await pages.deleted(hub_id, lambda deleted: may_restore(deleted, current_user, membership.role))
    ]


@router.get("/{page_id}", response_model=DeletedPageRead)
async def read_deleted_page(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> DeletedPageRead:
    membership = await require_to_read(session, pages, hub_id, page_id, current_user)
    return DeletedPageRead.of_tree(
        await pages.read_deleted(hub_id, page_id),
        lambda deleted: may_restore(deleted, current_user, membership.role),
    )


@router.post("/{page_id}/restore", response_model=PagePublic)
async def restore_deleted_page(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    pages: Pages = Depends(get_pages),
    current_user: User = Depends(get_current_user),
) -> Page:
    await require_to_restore(session, pages, hub_id, page_id, current_user)
    return await pages.restore_deleted(hub_id, page_id)
