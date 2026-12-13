"""Who may do what in a hub: one method per act, each running its act's checks in one fixed order (ADR 0015).

Built per request for one user, held by id alone, so that the global role reaches no
decision inside a hub (ADR 0008). A method answers with what it found on the way, or
raises the first refusal its act meets. Nothing is written, flushed or committed, and
nothing is remembered between calls.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import wraps
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.archived_hubs import is_archived
from course_work.hub_acts import HubAct
from course_work.models import Hub, HubMembership, HubRole, Page, User
from course_work.services.ai.model_giver import NO_MODEL_REGISTERED, Choice, ModelGiver, switched_off
from course_work.services.pages import DeletedPage, PageNotFound, Pages


class HubAccessRefused(Exception):
    """The act is refused. `str()` of it is the sentence shown to the user."""


# Told of each refusal by an act of `HubAccess` but that of a hub that does not exist: the act, the hub and the
# refusal. It records the refusal's security event; `HubAccess` itself writes nothing.
OnRefused = Callable[[HubAct, UUID, HubAccessRefused], Awaitable[None]]


async def _ignore(act: HubAct, hub_id: UUID, refused: HubAccessRefused) -> None:
    return None


def _act[Method: Callable[..., Awaitable]](act: HubAct) -> Callable[[Method], Method]:
    """An act of `HubAccess`: a refusal it raises is told to the module's `on_refused`, naming the act. No act asks
    another, so a refusal is told once, naming the act the caller asked."""

    def decorate(method: Method) -> Method:
        @wraps(method)
        async def asking(self: "HubAccess", hub_id: UUID, *args, **kwargs):
            try:
                return await method(self, hub_id, *args, **kwargs)
            except HubAccessRefused as refused:
                if not isinstance(refused, HubNotFound):
                    await self._on_refused(act, hub_id, refused)
                raise

        return asking

    return decorate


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


class HubWithoutEmbeddingModel(HubAccessRefused):
    """A chat session started, or a question asked, in a hub without its embedding model."""

    def __init__(self):
        super().__init__("The hub's search is unavailable: a system administrator can restore it")


class NoModelRegistered(HubAccessRefused):
    """A chat session started, or a question asked, while no model is registered (docs/adr/0027)."""

    def __init__(self):
        super().__init__(NO_MODEL_REGISTERED)


class NotCreatorOrHubAdministrator(HubAccessRefused):
    """An editor moving or deleting a page they did not create (ADR 0012)."""

    def __init__(self):
        super().__init__("Only the page's creator or a hub administrator may move or delete it")


@dataclass(frozen=True)
class Access:
    """A picture of the moment of asking: the hub, the asker's membership and hub role then."""

    hub: Hub
    membership: HubMembership

    @property
    def hub_role(self) -> HubRole:
        return self.membership.role

    @property
    def is_hub_administrator(self) -> bool:
        return self.hub_role == HubRole.admin

    @property
    def every_version(self) -> bool:
        """Whether the asker is served every version of a page and an attachment, the newest among them, or only
        those that have been current, the current one as the latest: editors and hub administrators are, viewers
        are not (docs/adr/0005)."""
        return self.hub_role != HubRole.viewer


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

    def __init__(
        self,
        session: AsyncSession,
        pages: Pages,
        user: User,
        model_giver: ModelGiver,
        on_refused: OnRefused = _ignore,
    ):
        self._session = session
        self._pages = pages
        self._user_id = user.id
        # Whether a hub's embedding model is available.
        self._model_giver = model_giver
        self._on_refused = on_refused

    @_act(HubAct.read)
    async def read(self, hub_id: UUID) -> Access:
        """Read the hub, its pages, their versions and its attachments: any member."""
        return await self._member(hub_id)

    @_act(HubAct.change)
    async def change(self, hub_id: UUID) -> Access:
        """Change pages and attachments: an editor or hub administrator, in a hub that is not archived.

        The hub role is checked before the archive.
        """
        return await self._change(hub_id)

    @_act(HubAct.dispose_of)
    async def dispose_of(self, hub_id: UUID, page_id: UUID) -> DisposingAccess:
        """Move or delete the page: as `change`, then the page in view in the hub (`PageNotFound`),
        then its creator or a hub administrator (ADR 0012). The archive is checked before the page.

        Only the page itself is looked at, not the pages under it; a page with no recorded
        creator is disposed of by hub administrators only.
        """
        access = await self._change(hub_id)
        page = await self._pages.get(hub_id, page_id)
        if not (access.is_hub_administrator or page.created_by_id == self._user_id):
            raise NotCreatorOrHubAdministrator()
        return DisposingAccess(**vars(access), page=page)

    @_act(HubAct.list_deleted)
    async def list_deleted(self, hub_id: UUID) -> DeletedPagesAccess:
        """List the deleted pages: an editor or hub administrator, archived hub or not."""
        access = await self._changer(hub_id)
        return DeletedPagesAccess(**vars(access))

    @_act(HubAct.read_deleted)
    async def read_deleted(self, hub_id: UUID, page_id: UUID) -> DeletedPageAccess:
        """Read a deleted page: a member who may restore it, archived hub or not.

        A page that is not a deleted page that can still be restored, or one the member may
        not restore, is refused as a page that does not exist (`PageNotFound`).
        """
        return await self._read_deleted(hub_id, page_id)

    @_act(HubAct.restore_deleted)
    async def restore_deleted(self, hub_id: UUID, page_id: UUID) -> DeletedPageAccess:
        """Restore a deleted page: as `read_deleted`, then a hub that is not archived."""
        access = await self._read_deleted(hub_id, page_id)
        _require_not_archived(access.hub)
        return access

    @_act(HubAct.ask)
    async def ask(self, hub_id: UUID) -> Access:
        """Start a chat session or ask a question: any member, in a hub that is not archived, while a model is
        registered, then not without its embedding model."""
        access = await self._member(hub_id)
        if is_archived(access.hub):
            raise HubArchived()
        if self._model_giver.no_model_registered():
            raise NoModelRegistered()
        if await self.is_without_embedding_model(hub_id):
            raise HubWithoutEmbeddingModel()
        return access

    @_act(HubAct.administer)
    async def administer(self, hub_id: UUID) -> Access:
        """Manage the members and settings of the hub: a hub administrator."""
        return await self._administer(hub_id)

    @_act(HubAct.read_gap_report)
    async def read_gap_report(self, hub_id: UUID) -> Access:
        """Read the hub's gap report: an editor or hub administrator, archived hub or not, with its embedding model or not."""
        return await self._changer(hub_id)

    @_act(HubAct.read_question_records)
    async def read_question_records(self, hub_id: UUID) -> Access:
        """Read the hub's question records: a hub administrator, archived hub or not, with its embedding model or
        not."""
        return await self._administer(hub_id)

    @_act(HubAct.attend_to)
    async def attend_to(self, hub_id: UUID) -> Access:
        """Take a version off the "needs attention" list, approve or reject a held one, or change the hub's model
        policy and models: a hub administrator, in a hub that is not archived.

        The hub role is checked before the archive. Listing the versions that need attention is `administer`.
        """
        access = await self._administer(hub_id)
        _require_not_archived(access.hub)
        return access

    async def answer_stopped_by(self, hub_id: UUID) -> HubAccessRefused | None:
        """What stops an answer that is arriving, or None while it may go on: the asker is no longer a member, then
        the hub is archived, then it is without its embedding model.

        Each is read from the database at this moment, not from a hub loaded earlier. Never raises.
        """
        is_member = await self._session.scalar(
            select(exists().where(HubMembership.hub_id == hub_id, HubMembership.user_id == self._user_id))
        )
        if not is_member:
            return NotAMember()
        if await self._session.scalar(select(exists().where(Hub.id == hub_id, Hub.archived_at.is_not(None)))):
            return HubArchived()
        if await self.is_without_embedding_model(hub_id):
            return HubWithoutEmbeddingModel()
        return None

    async def is_without_embedding_model(self, hub_id: UUID) -> bool:
        """Whether the hub is without its embedding model now; checks no access. The switched-off providers are read
        at this moment; a hub's embedding model never changes (docs/adr/0017)."""
        # Read afresh, not from a hub this session loaded earlier, which is left as it is.
        row = (
            await self._session.execute(
                select(Hub.model_policy, Hub.embedding_provider, Hub.embedding_model).where(Hub.id == hub_id)
            )
        ).one_or_none()
        if row is None:
            return False
        policy, provider, model = row
        embedding = None if model is None else Choice(provider, model)
        return self._model_giver.is_without(policy, embedding, await switched_off(self._session))

    async def _change(self, hub_id: UUID) -> Access:
        access = await self._changer(hub_id)
        _require_not_archived(access.hub)
        return access

    async def _read_deleted(self, hub_id: UUID, page_id: UUID) -> DeletedPageAccess:
        access = await self._member(hub_id)
        deleted = await self._pages.deleted_page(hub_id, page_id)
        deleted_access = DeletedPageAccess(**vars(access), deleted=deleted)
        if not deleted_access.may_restore(deleted):
            raise PageNotFound()
        return deleted_access

    async def _administer(self, hub_id: UUID) -> Access:
        access = await self._member(hub_id)
        if not access.is_hub_administrator:
            raise InsufficientHubRole()
        return access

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
        return Access(hub=hub, membership=membership)


def _require_not_archived(hub: Hub) -> None:
    if is_archived(hub):
        raise HubReadOnly()
