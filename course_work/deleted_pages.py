"""Who may list, read and restore the deleted pages of a hub.

The rules about deleted pages themselves live in `course_work.services.pages`. Routes ask here.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from course_work.archived_hubs import require_changeable
from course_work.deps import HUB_WRITE_ROLES, get_hub_or_404, require_hub_access, require_hub_role
from course_work.models import HubMembership, HubRole, User
from course_work.services.pages import DeletedPage, PageNotFound, Pages


def may_restore(deleted: DeletedPage, user: User, hub_role: HubRole) -> bool:
    """Whether someone with this hub role, the one they have now, may list and restore the deleted page.

    A hub administrator may, any deleted page of the hub; an editor, a page they created, unless the
    person who deleted it was a hub administrator of the hub when they deleted.
    """
    if hub_role == HubRole.admin:
        return True
    return (
        hub_role == HubRole.editor
        and deleted.page.created_by_id == user.id
        and not deleted.deletion.by_hub_administrator
    )


async def may_read(pages: Pages, hub_id: UUID, page_id: UUID, user: User, hub_role: HubRole) -> bool:
    """Whether someone with this hub role may read the page as a deleted page: whoever may restore it.

    False for a page that is not a deleted page that can still be restored.
    """
    try:
        deleted = await pages.deleted_page(hub_id, page_id)
    except PageNotFound:
        return False
    return may_restore(deleted, user, hub_role)


async def require_to_list(session: AsyncSession, hub_id: UUID, user: User) -> HubMembership:
    """Require a hub role that has the list of deleted pages, archived hub or not; returns the membership.

    Hub administrators and editors have it; a viewer is refused (403).
    """
    await get_hub_or_404(session, hub_id)
    return await require_hub_role(session, hub_id, user, HUB_WRITE_ROLES)


async def require_to_read(session: AsyncSession, pages: Pages, hub_id: UUID, page_id: UUID, user: User) -> HubMembership:
    """Require that the user may read the deleted page, archived hub or not; returns the membership.

    Whoever may restore a deleted page may read it. Membership is checked first (403), then
    that the page is a deleted page the user may restore (`PageNotFound` otherwise, as for
    a page that does not exist).
    """
    await get_hub_or_404(session, hub_id)
    return await _require_reader(session, pages, hub_id, page_id, user)


async def require_to_restore(session: AsyncSession, pages: Pages, hub_id: UUID, page_id: UUID, user: User) -> None:
    """Require that the user may restore the deleted page, in a hub that can be changed.

    As `require_to_read`, then that the hub is not archived (403).
    """
    hub = await get_hub_or_404(session, hub_id)
    await _require_reader(session, pages, hub_id, page_id, user)
    require_changeable(hub)


async def _require_reader(session: AsyncSession, pages: Pages, hub_id: UUID, page_id: UUID, user: User) -> HubMembership:
    membership = await require_hub_access(session, hub_id, user)
    if not await may_read(pages, hub_id, page_id, user, membership.role):
        raise PageNotFound()
    return membership
