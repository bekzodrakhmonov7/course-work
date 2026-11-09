"""Admin router — admin-only operations."""

from fastapi import APIRouter, Depends, Request

from course_work.deps import get_search_index, require_admin
from course_work.models import User
from course_work.rate_limit import limiter
from course_work.schemas import ReindexResponse, ReindexResult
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
