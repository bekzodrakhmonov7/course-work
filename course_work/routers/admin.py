"""Admin router — admin-only operations."""

import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.deps import get_db, require_admin
from course_work.models import Page, User
from course_work.rate_limit import limiter
from course_work.schemas import ReindexResponse, ReindexResult
from course_work.services.rag.indexer import reindex_page

logger = logging.getLogger(__name__)
router = APIRouter(tags=["admin"])


@router.post("/admin/reindex", response_model=ReindexResponse)
@limiter.limit("1/10minute")
async def admin_reindex(
    request: Request,
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> ReindexResponse:
    """Reindex all page content + attachments with the current embedding model."""
    pages = await session.scalars(select(Page))
    page_list = list(pages)

    results: list[ReindexResult] = []
    reindexed = 0
    failed = 0

    for page in page_list:
        page_session_factory = async_sessionmaker(session.bind, expire_on_commit=False)
        async with page_session_factory() as page_session:
            try:
                chunks = await reindex_page(page_session, page.id)
                results.append(
                    ReindexResult(
                        page_id=page.id,
                        status="ok",
                        chunks=chunks,
                    )
                )
                reindexed += 1
            except Exception:
                logger.exception("Reindex failed for page %s", page.id)
                results.append(
                    ReindexResult(
                        page_id=page.id,
                        status="error",
                        error="internal error",
                    )
                )
                failed += 1

    return ReindexResponse(
        total_pages=len(page_list),
        reindexed=reindexed,
        failed=failed,
        results=results,
    )
