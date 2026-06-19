from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work.audit import add_audit_log
from course_work.deps import get_current_user, get_db, get_hub_or_404, require_hub_role
from course_work.models import HubRole, Page, PageComment, User
from course_work.schemas import CommentCreate, CommentPublic, CommentUpdate

router = APIRouter(prefix="/hubs/{hub_id}/pages/{page_id}/comments", tags=["comments"])

_COMMENTER_ROLES = {HubRole.admin, HubRole.editor, HubRole.viewer}
_MODERATOR_ROLES = {HubRole.admin, HubRole.editor}


async def _get_page_or_404(session: AsyncSession, hub_id: UUID, page_id: UUID) -> Page:
    page = await session.scalar(
        select(Page).where(Page.id == page_id, Page.hub_id == hub_id)
    )
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Page not found"
        )
    return page


async def _get_comment_or_404(
    session: AsyncSession, hub_id: UUID, page_id: UUID, comment_id: UUID
) -> PageComment:
    comment = await session.scalar(
        select(PageComment)
        .options(selectinload(PageComment.created_by))
        .where(
            PageComment.id == comment_id,
            PageComment.page_id == page_id,
        )
    )
    if comment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found"
        )
    return comment


@router.post("", response_model=CommentPublic, status_code=status.HTTP_201_CREATED)
async def create_comment(
    hub_id: UUID,
    page_id: UUID,
    payload: CommentCreate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PageComment:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, _COMMENTER_ROLES)
    await _get_page_or_404(session, hub_id, page_id)

    if payload.parent_comment_id is not None:
        parent = await session.scalar(
            select(PageComment).where(
                PageComment.id == payload.parent_comment_id,
                PageComment.page_id == page_id,
            )
        )
        if parent is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Parent comment not found on this page",
            )

    comment = PageComment(
        page_id=page_id,
        parent_comment_id=payload.parent_comment_id,
        body=payload.body,
        created_by_id=current_user.id,
    )
    session.add(comment)
    await session.flush()

    add_audit_log(
        session,
        action="page.comment_created",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        page_id=page_id,
        metadata={
            "comment_id": str(comment.id),
            "parent_comment_id": str(payload.parent_comment_id)
            if payload.parent_comment_id
            else None,
        },
    )
    await session.commit()
    await session.refresh(comment)
    # Eager-load created_by for the response.
    await session.refresh(comment, attribute_names=["created_by"])
    return comment


@router.get("", response_model=list[CommentPublic])
async def list_comments(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PageComment]:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, _COMMENTER_ROLES)
    await _get_page_or_404(session, hub_id, page_id)

    result = await session.scalars(
        select(PageComment)
        .options(selectinload(PageComment.created_by))
        .where(PageComment.page_id == page_id)
        .order_by(PageComment.created_at.asc())
    )
    return list(result)


@router.patch("/{comment_id}", response_model=CommentPublic)
async def update_comment(
    hub_id: UUID,
    page_id: UUID,
    comment_id: UUID,
    payload: CommentUpdate,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PageComment:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, _COMMENTER_ROLES)
    await _get_page_or_404(session, hub_id, page_id)
    comment = await _get_comment_or_404(session, hub_id, page_id, comment_id)

    if comment.created_by_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only edit your own comments",
        )

    comment.body = payload.body
    add_audit_log(
        session,
        action="page.comment_updated",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        page_id=page_id,
        metadata={"comment_id": str(comment.id)},
    )
    await session.commit()
    await session.refresh(comment)
    await session.refresh(comment, attribute_names=["created_by"])
    return comment


@router.delete("/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_comment(
    hub_id: UUID,
    page_id: UUID,
    comment_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    await get_hub_or_404(session, hub_id)
    # Any member can reach this endpoint; per-comment authorization below.
    membership = await require_hub_role(session, hub_id, current_user, _COMMENTER_ROLES)
    await _get_page_or_404(session, hub_id, page_id)
    comment = await _get_comment_or_404(session, hub_id, page_id, comment_id)

    is_author = comment.created_by_id == current_user.id
    is_moderator = current_user.is_superuser or (
        membership is not None and membership.role in _MODERATOR_ROLES
    )
    if not is_author and not is_moderator:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own comments or moderate as an editor/admin",
        )

    # Count replies for audit before cascade removes them.
    replies_count = await session.scalar(
        select(func.count(PageComment.id)).where(
            PageComment.parent_comment_id == comment.id
        )
    )
    had_replies = int(replies_count or 0) > 0

    await session.delete(comment)
    add_audit_log(
        session,
        action="page.comment_deleted",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        page_id=page_id,
        metadata={
            "comment_id": str(comment_id),
            "had_replies": had_replies,
        },
    )
    await session.commit()
