"""Who may do what in a hub: one method per act, each running its act's checks in one fixed order (ADR 0015).

Built per request for one user, held by id alone, so that the global role reaches no
decision inside a hub (ADR 0008). A method answers with what it found on the way, or
raises the first refusal its act meets. Nothing is written, flushed or committed, and
nothing is remembered between calls.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Hub, HubMembership, HubRole, Page, User
from course_work.services.pages import DeletedPage, PageNotFound, Pages


class HubAccessRefused(Exception):
    """The act is refused. `str()` of it is the sentence shown to the user."""


class HubNotFound(HubAccessRefused):
    def __init__(self):
        super().__init__("Hub not found")


class NotAMember(HubAccessRefused):
    def __init__(self):
        super().__init__("Hub access required")


class InsufficientHubRole(HubAccessRefused):
    def __init__(self):
        super().__init__("Insufficient hub role")


class HubReadOnly(HubAccessRefused):
    """A change, or restoring a deleted page, in an archived hub."""

    def __init__(self):
        super().__init__("Hub is read-only")


class HubArchived(HubAccessRefused):
    """A chat session started, or a question asked, in an archived hub."""

    def __init__(self):
        super().__init__("Hub is archived")


class NotCreatorOrHubAdministrator(HubAccessRefused):
    """An editor moving or deleting a page they did not create (ADR 0012)."""

    def __init__(self):
        super().__init__("Only the page's creator or a hub administrator may move or delete it")


@dataclass(frozen=True)
class Access:
    """A picture of the moment of asking: the hub, the asker's membership and hub role then."""

    hub: Hub
    membership: HubMembership
    hub_role: HubRole

    @property
    def is_hub_administrator(self) -> bool:
        return self.hub_role == HubRole.admin


@dataclass(frozen=True)
class DisposingAccess(Access):
    """Access to move or delete the page, which was found in view in the hub."""

    page: Page


@dataclass(frozen=True)
class DeletedPagesAccess(Access):
    """Access to the deleted pages of the hub, which says of each whether the asker may restore it."""

    def may_restore(self, deleted: DeletedPage) -> bool:
        """A hub administrator may, any deleted page; an editor, a page they created that no hub
        administrator deleted; a viewer, none (ADR 0012). Makes no query."""
        if self.hub_role == HubRole.admin:
            return True
        return (
            self.hub_role == HubRole.editor
            and deleted.page.created_by_id == self.membership.user_id
            and not deleted.deletion.by_hub_administrator
        )


@dataclass(frozen=True)
class DeletedPageAccess(DeletedPagesAccess):
    """Access to one deleted page, which the asker may restore."""

    deleted: DeletedPage


class HubAccess:
    """Who may do what in a hub, asked for one user."""

    def __init__(self, session: AsyncSession, pages: Pages, user: User):
        self._session = session
        self._pages = pages
        self._user_id = user.id

    async def read(self, hub_id: UUID) -> Access:
        """Read the hub, its pages, their versions and its attachments: any member."""
        return await self._member(hub_id)

    async def change(self, hub_id: UUID) -> Access:
        """Change pages and attachments: an editor or hub administrator, in a hub that is not archived.

        The hub role is checked before the archive.
        """
        access = await self._changer(hub_id)
        _require_not_archived(access.hub)
        return access

    async def dispose_of(self, hub_id: UUID, page_id: UUID) -> DisposingAccess:
        """Move or delete the page: as `change`, then the page in view in the hub (`PageNotFound`),
        then its creator or a hub administrator (ADR 0012). The archive is checked before the page.

        Only the page itself is looked at, not the pages under it; a page with no recorded
        creator is disposed of by hub administrators only.
        """
        access = await self.change(hub_id)
        page = await self._pages.get(hub_id, page_id)
        if not (access.is_hub_administrator or page.created_by_id == self._user_id):
            raise NotCreatorOrHubAdministrator()
        return DisposingAccess(hub=access.hub, membership=access.membership, hub_role=access.hub_role, page=page)

    async def list_deleted(self, hub_id: UUID) -> DeletedPagesAccess:
        """List the deleted pages: an editor or hub administrator, archived hub or not."""
        access = await self._changer(hub_id)
        return DeletedPagesAccess(hub=access.hub, membership=access.membership, hub_role=access.hub_role)

    async def read_deleted(self, hub_id: UUID, page_id: UUID) -> DeletedPageAccess:
        """Read a deleted page: a member who may restore it, archived hub or not.

        A page that is not a deleted page that can still be restored, or one the member may
        not restore, is refused as a page that does not exist (`PageNotFound`).
        """
        access = await self._member(hub_id)
        deleted = await self._pages.deleted_page(hub_id, page_id)
        answer = DeletedPageAccess(
            hub=access.hub, membership=access.membership, hub_role=access.hub_role, deleted=deleted
        )
        if not answer.may_restore(deleted):
            raise PageNotFound()
        return answer

    async def restore_deleted(self, hub_id: UUID, page_id: UUID) -> DeletedPageAccess:
        """Restore a deleted page: as `read_deleted`, then a hub that is not archived."""
        answer = await self.read_deleted(hub_id, page_id)
        _require_not_archived(answer.hub)
        return answer

    async def ask(self, hub_id: UUID) -> Access:
        """Start a chat session or ask a question: any member, in a hub that is not archived."""
        access = await self._member(hub_id)
        if access.hub.archived_at is not None:
            raise HubArchived()
        return access

    async def administer(self, hub_id: UUID) -> Access:
        """Manage the members and settings of the hub: a hub administrator."""
        access = await self._member(hub_id)
        if not access.is_hub_administrator:
            raise InsufficientHubRole()
        return access

    async def answer_may_go_on(self, hub_id: UUID) -> bool:
        """Whether an answer that is arriving may go on: the asker is still a member, then the hub is not archived.

        Both are read from the database at this moment, not from a hub loaded earlier. Never refuses.
        """
        is_member = await self._session.scalar(
            select(exists().where(HubMembership.hub_id == hub_id, HubMembership.user_id == self._user_id))
        )
        return bool(is_member) and not await self._session.scalar(
            select(exists().where(Hub.id == hub_id, Hub.archived_at.is_not(None)))
        )

    async def _changer(self, hub_id: UUID) -> Access:
        access = await self._member(hub_id)
        if access.hub_role not in (HubRole.admin, HubRole.editor):
            raise InsufficientHubRole()
        return access

    async def _member(self, hub_id: UUID) -> Access:
        hub = await self._session.get(Hub, hub_id)
        if hub is None:
            raise HubNotFound()
        membership = await self._session.scalar(
            select(HubMembership).where(HubMembership.hub_id == hub_id, HubMembership.user_id == self._user_id)
        )
        if membership is None:
            raise NotAMember()
        return Access(hub=hub, membership=membership, hub_role=membership.role)


def _require_not_archived(hub: Hub) -> None:
    # shortcut: not `archived_hubs.is_archived`, which imports `deps`, which builds this module;
    # use it once `archived_hubs` loses its access checks and no longer imports `deps`.
    if hub.archived_at is not None:
        raise HubReadOnly()
