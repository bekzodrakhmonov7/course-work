"""Admin router — admin-only operations."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_db, get_search_index, require_admin
from course_work.hub_administrators import active_hub_administrator_exists
from course_work.models import Hub, User
from course_work.rate_limit import limiter
from course_work.schemas import HubDirectoryEntry, ReindexResponse, ReindexResult
from course_work.services.search_index import SearchIndex

router = APIRouter(tags=["admin"])


@router.post("/admin/reindex", response_model=ReindexResponse)
@limiter.limit("1/10minute")
async def admin_reindex(
    request: Request,
    _: User = Depends(require_admin),
    search_index: SearchIndex = Depends(get_search_index),
) -> ReindexResponse:
    """Reindex all page content + attachments with the current embedding model."""
    pages = await search_index.rebuild()
    failed = sum(1 for page in pages if not page.ok)
    return ReindexResponse(
        total_pages=len(pages),
        reindexed=len(pages) - failed,
        failed=failed,
        results=[
            ReindexResult(page_id=page.page_id, status="ok", chunks=page.passages)
            if page.ok
            else ReindexResult(page_id=page.page_id, status="error", error=page.error)
            for page in pages
        ],
    )


@router.get("/admin/hubs", response_model=list[HubDirectoryEntry])
async def hub_directory(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> list[HubDirectoryEntry]:
    """The hub directory: every hub, with nothing of its content and nothing of who its members are."""
    rows = await session.execute(
        select(Hub.id, Hub.name, Hub.description, active_hub_administrator_exists(Hub.id)).order_by(
            Hub.name, Hub.id
        )
    )
    return [
        HubDirectoryEntry(
            id=hub_id, name=name, description=description, has_active_hub_administrator=has_administrator
        )
        for hub_id, name, description, has_administrator in rows
    ]
