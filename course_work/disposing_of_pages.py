"""Who may dispose of a page, that is move it or delete it (docs/adr/0012).

Editing a page is open to every editor; disposing of it is not. Routes ask here.
"""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.archived_hubs import require_to_change
from course_work.models import HubMembership, HubRole, Page, User
from course_work.services.pages import Pages


def may_dispose_of(page: Page, user: User, hub_role: HubRole) -> bool:
    """Whether someone with this hub role in the page's hub may move or delete the page.

    A hub administrator may, for any page; an editor, for a page they created. Only the
    page itself is looked at, not the pages under it. A page with no recorded creator is
    disposed of by hub administrators only.
    """
    return hub_role == HubRole.admin or (hub_role == HubRole.editor and page.created_by_id == user.id)


async def require_to_dispose_of(
    session: AsyncSession, pages: Pages, hub_id: UUID, page_id: UUID, user: User
) -> HubMembership:
    """Require that the user may move or delete the page, in a hub that can be changed; returns the membership.

    The hub role is checked first, then that the page is in the hub (`PageNotFound`), then whose page it is (403).
    """
    membership = await require_to_change(session, hub_id, user)
    page = await pages.get(hub_id, page_id)
    if not may_dispose_of(page, user, membership.role):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the page's creator or a hub administrator may move or delete it",
        )
    return membership
