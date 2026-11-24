"""Pages: every rule about creating, saving, moving, restoring and deleting a page."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import delete, func, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, with_expression

from course_work.database import upkeep
from course_work.models import VERSIONS_BEEN_CURRENT, Attachment, Deletion, IndexingWork, Page, PageVersion, User
from course_work.services.attachments import Attachments
from course_work.services.indexing import cancel_waiting_work, queue_the_newest
from course_work.services.indexing_queue import make_room

from ._content import sanitize_html
from ._period import restorable_days


class PageError(Exception):
    """A page operation was refused. `str()` of it is a message fit to show the user."""


class NotFound(PageError):
    """What the operation names does not exist in this hub. Every other `PageError` is a broken rule."""


class PageNotFound(NotFound):
    def __init__(self):
        super().__init__("Page not found")


class ParentNotFound(NotFound):
    def __init__(self):
        super().__init__("Parent page not found in this hub")


class VersionNotFound(NotFound):
    def __init__(self):
        super().__init__("Version not found")


class InvalidMove(PageError):
    """The move would put a page under itself or under one of its own child pages."""


class AlreadyLatest(PageError):
    def __init__(self):
        super().__init__("Already the latest version")


_FOR_DISPLAY = (
    selectinload(Page.created_by),
    selectinload(Page.updated_by),
    selectinload(Page.attachments),
)
# As a viewer is served a page (`CurrentPage`): with the author of its current version, and its attachments counting
# the versions that have been current, so that nothing of a newer version shows.
_FOR_VIEWERS = (
    selectinload(Page.created_by),
    selectinload(Page.updated_by),
    selectinload(Page.attachments).options(with_expression(Attachment.version_count, VERSIONS_BEEN_CURRENT)),
    selectinload(Page.current_version).selectinload(PageVersion.created_by),
)

# A page that is not deleted. Every operation but those on deleted pages sees only these.
_IN_VIEW = Page.deletion_id.is_(None)
# A page that has a current version, and so is shown to viewers.
_IS_CURRENT = Page.current_version_id.is_not(None)


@dataclass(frozen=True)
class CurrentPage:
    """A page as a viewer is served it: at its current version (docs/adr/0005)."""

    page: Page
    version: PageVersion
    # Whether it stands at the top of the hub for a viewer: its parent has no current version yet.
    top_level: bool


@dataclass(frozen=True)
class DeletedPage:
    """A deleted page as the list of deleted pages shows it."""

    page: Page
    deletion: Deletion
    # How many pages under it would come back with it.
    pages_under: int
    # Whether its parent is deleted too, so that restoring it puts it at the top of the hub.
    parent_is_deleted: bool
    # The page that was deleted, when this one went with it; None for the page that was deleted.
    deleted_with: Page | None


@dataclass(frozen=True)
class DeletedTree:
    """A deleted page as it is read before restoring it: with the pages under it that would come back with it."""

    deleted: DeletedPage
    # The child pages that would come back with it, each with those under it, by title.
    child_pages: list[DeletedTree]


class Pages:
    """The pages of the wiki, as one request sees them.

    Rules kept here, and nowhere else:
      - content is stored sanitized to the content schema;
      - a page always has exactly one latest version; only a save that changes
        the content writes a version, and renaming or moving a page never does;
      - pages of a hub form a tree: a page cannot go under itself or its child pages,
        and moving, deleting and restoring a deleted page in one hub are judged one at a
        time, so changes at once make no cycle and leave no page in view under a deleted one;
      - deleting a page makes it and every page under it that is not deleted yet
        point at one new deletion, restorable for the period of restoring in force then; nothing is erased;
      - a deleted page is out of view: every operation but those on deleted pages
        answers for it as for a page that does not exist;
      - a viewer reads a page at its current version and lists only the versions that
        have been current; a page with no current version is to a viewer as a page that
        does not exist, and a page under it stands at the top of the hub for them;
      - restoring a deleted page brings it back with every page under it of the same
        deletion; a page whose parent is still deleted comes back at the top of the hub;
      - a deleted page whose time to be restored has passed is erased for good, in
        passing, whenever a page is deleted and whenever the deleted pages are listed.

    Every operation takes the hub and finds the page inside it, raising
    `PageNotFound` otherwise. Refusals are `PageError`s (a `NotFound` one, or
    a broken rule); who may do what is the caller's business.

    Each writing operation commits the session it was given, which also commits
    whatever else the caller had pending in it. Every version is committed with
    its indexing work, which the worker does (docs/adr/0013). Deleting a page cancels
    the indexing work of its versions and its attachments' versions, so that nothing
    runs for it while it is deleted; its passages stay in the index and searching
    leaves them out. Restoring it brings its current versions back into answers at
    once and writes work for each newest version, of the page and of its attachments,
    that is not current. Erasing takes the passages along with the rows, and defers
    erasing the bytes.

    Dependencies, handed in once:
      session       the request's database session
      attachments   erases the bytes of the attachments on erased pages;
                    must work over the same session
      now           the clock deletions are dated, restoring is refused and
                    indexing work is made due by
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        attachments: Attachments,
        now: Callable[[], datetime],
    ):
        self._session = session
        self._attachments = attachments
        self._now = now

    # ----- reading -----

    async def get(self, hub_id: UUID, page_id: UUID) -> Page:
        """The page as stored now, with its authors, attachments and latest version number."""
        page = await self._session.scalar(
            select(Page)
            .options(*_FOR_DISPLAY)
            .where(Page.id == page_id, Page.hub_id == hub_id, _IN_VIEW)
            # The session may hold this page from before a write; read it afresh.
            .execution_options(populate_existing=True)
        )
        if page is None:
            raise PageNotFound()
        return page

    async def of_hub(self, hub_id: UUID) -> list[Page]:
        """Every page of the hub, most recently changed first."""
        result = await self._session.scalars(
            select(Page)
            .options(*_FOR_DISPLAY)
            .where(Page.hub_id == hub_id, _IN_VIEW)
            .order_by(Page.updated_at.desc())
            .execution_options(populate_existing=True)
        )
        return list(result)

    async def versions(self, hub_id: UUID, page_id: UUID, *, every_version: bool) -> list[PageVersion]:
        """The page's versions, newest first.

        Without `every_version`, as a viewer is served them: only the versions that
        have been current, of a page that has a current version (`PageNotFound` otherwise).
        """
        if every_version:
            await self._require(hub_id, page_id)
        else:
            await self.current(hub_id, page_id)
        shown = true() if every_version else PageVersion.has_been_current.is_(True)
        result = await self._session.scalars(
            select(PageVersion)
            .options(selectinload(PageVersion.created_by))
            .where(PageVersion.page_id == page_id, shown)
            .order_by(PageVersion.version_number.desc())
            .execution_options(populate_existing=True)
        )
        return list(result)

    async def current(self, hub_id: UUID, page_id: UUID) -> CurrentPage:
        """The page at its current version; `PageNotFound` while it has none."""
        page = await self._session.scalar(
            select(Page)
            .options(*_FOR_VIEWERS)
            .where(Page.id == page_id, Page.hub_id == hub_id, _IN_VIEW, _IS_CURRENT)
            .execution_options(populate_existing=True)
        )
        if page is None or page.current_version is None:
            raise PageNotFound()
        parent_is_current = page.parent_id is None or (
            await self._session.scalar(select(Page.id).where(Page.id == page.parent_id, _IS_CURRENT)) is not None
        )
        return CurrentPage(page, page.current_version, top_level=not parent_is_current)

    async def current_of_hub(self, hub_id: UUID) -> list[CurrentPage]:
        """Every page of the hub that has a current version, at it, the one whose current version was saved last
        first."""
        pages = list(
            await self._session.scalars(
                select(Page)
                .options(*_FOR_VIEWERS)
                .join(PageVersion, PageVersion.id == Page.current_version_id)
                .where(Page.hub_id == hub_id, _IN_VIEW)
                .order_by(PageVersion.created_at.desc())
                .execution_options(populate_existing=True)
            )
        )
        # A page in view stands under a page in view, so a parent left out has no current version.
        listed = {page.id for page in pages}
        return [
            CurrentPage(page, page.current_version, top_level=page.parent_id not in listed | {None})
            for page in pages
        ]

    # ----- writing -----

    async def create(
        self,
        hub_id: UUID,
        author: User,
        title: str,
        content: str = "",
        parent_id: UUID | None = None,
    ) -> Page:
        """Add a page to the hub, at the top or as a child page of `parent_id`. Its text is version 1."""
        if parent_id is not None and not await self._exists(hub_id, parent_id):
            raise ParentNotFound()
        await make_room(self._session, hub_id, author.id)

        page = Page(
            hub_id=hub_id,
            parent_id=parent_id,
            title=title,
            content=sanitize_html(content),
            created_by_id=author.id,
            updated_by_id=author.id,
        )
        self._session.add(page)
        await self._session.flush()
        await self._append_version(page, author)
        return await self._committed(hub_id, page.id)

    async def save(
        self,
        hub_id: UUID,
        page_id: UUID,
        editor: User,
        title: str | None = None,
        content: str | None = None,
    ) -> Page:
        """Set the page's title and/or content (None leaves that one as it is).

        Adds a version, with its indexing work, only if the sanitized content
        differs from what is stored. A save that changes the title alone renames
        the page: no version and no work are written, and the passages and the
        version answers come from stay as they are. A save that changes neither
        writes nothing and returns the page as is.
        """
        page = await self.get(hub_id, page_id)
        new_title = page.title if title is None else title
        new_content = page.content if content is None else sanitize_html(content)
        if (new_title, new_content) == (page.title, page.content):
            return page
        if new_content != page.content:
            await make_room(self._session, hub_id, editor.id)

        page.title = new_title
        page.updated_by_id = editor.id
        if new_content != page.content:
            page.content = new_content
            await self._append_version(page, editor)
        return await self._committed(hub_id, page.id)

    async def move(self, hub_id: UUID, page_id: UUID, parent_id: UUID | None) -> Page:
        """Put the page under `parent_id`, or at the top of the hub for None.

        A page's place is not part of its text: no version is added and the
        search index is not told.

        The move holds the hub's tree until its transaction ends, and the next
        move, deletion or restoring in the hub waits: two moves arriving at once are judged
        one after another, so they cannot put two pages each under the other.
        """
        await self._hold_tree_of(hub_id)
        page = await self.get(hub_id, page_id)
        if parent_id == page.parent_id:
            return page
        if parent_id is not None:
            if parent_id == page.id:
                raise InvalidMove("A page cannot be its own parent")
            if not await self._exists(hub_id, parent_id):
                raise ParentNotFound()
            if await self._is_under(parent_id, page.id):
                raise InvalidMove("Cannot set a descendant page as parent")

        page.parent_id = parent_id
        await self._session.commit()
        return await self.get(hub_id, page.id)

    async def restore(self, hub_id: UUID, page_id: UUID, version_id: UUID, editor: User) -> Page:
        """Make an earlier version's title and content the page's text again, as a new version.

        History is never rewritten, and the restore is recorded even when the
        text already reads the same. The newest version cannot be restored.
        """
        page = await self.get(hub_id, page_id)
        version = await self._session.scalar(
            select(PageVersion).where(PageVersion.id == version_id, PageVersion.page_id == page.id)
        )
        if version is None:
            raise VersionNotFound()
        if version.version_number == page.latest_version_number:
            raise AlreadyLatest()
        await make_room(self._session, hub_id, editor.id)

        page.title = version.title
        page.content = version.content
        page.updated_by_id = editor.id
        await self._append_version(page, editor)
        return await self._committed(hub_id, page.id)

    async def delete(self, hub_id: UUID, page_id: UUID, by: User, *, by_hub_administrator: bool) -> None:
        """Make the page a deleted page, with every page under it that is not deleted yet.

        They all point at one new deletion, which records who deleted, whether that
        person was a hub administrator of the hub, when, and until when the pages can
        be restored, by the period of restoring in force now. A page under it deleted
        earlier keeps its own deletion. Versions, attachments, their bytes and passages
        stay as they are; their waiting indexing work is cancelled. Deleting then erases
        every deleted page of the wiki whose time has passed.

        It holds the hub's tree, as a move does, so that a page moved meanwhile goes
        with it if it was put under it, and stays if it was taken out from under it.
        """
        await self._hold_tree_of(hub_id)
        await self._require(hub_id, page_id)
        at = self._now()
        deletion = Deletion(
            hub_id=hub_id,
            deleted_by_id=by.id,
            deleted_at=at,
            by_hub_administrator=by_hub_administrator,
            restorable_until=at + timedelta(days=await restorable_days(self._session)),
        )
        self._session.add(deletion)
        await self._session.flush()
        await self._session.execute(
            update(Page)
            .where(Page.id.in_(await self._with_child_pages(page_id)), _IN_VIEW)
            # Deleting is not a change of the page: it keeps its place among the recently changed.
            .values(deletion_id=deletion.id, updated_at=Page.updated_at)
        )
        await cancel_waiting_work(self._session, Page.deletion_id == deletion.id)
        await self._session.commit()
        await self._erase_past_their_time()

    # ----- deleted pages -----

    async def deleted(self, hub_id: UUID, restorable: Callable[[DeletedPage], bool]) -> list[DeletedPage]:
        """The deleted pages of the hub that can still be restored, most recently deleted first.

        One entry per top of what `restorable` lets through inside each deletion: a page it
        lets through with no page above it in the same deletion that it lets through. For
        someone who may restore every page, that is the page that was deleted.
        Asking erases every deleted page of the wiki whose time has passed.
        """
        await self._erase_past_their_time()
        tree = await self._tree(hub_id)
        every = await self._deleted(hub_id, tree)
        by_id = {entry.page.id: entry for entry in every}
        return [
            entry
            for entry in every
            if restorable(entry)
            and not any(restorable(by_id[above]) for above in _above_in_its_deletion(entry.page.id, tree))
        ]

    async def deleted_page(self, hub_id: UUID, page_id: UUID) -> DeletedPage:
        """The deleted page, if it can still be restored; `PageNotFound` for any other page."""
        for entry in await self._deleted(hub_id, await self._tree(hub_id)):
            if entry.page.id == page_id:
                return entry
        raise PageNotFound()

    async def read_deleted(self, hub_id: UUID, page_id: UUID) -> DeletedTree:
        """The deleted page with its attachments and the tree of the pages under it that would come back with it.

        `PageNotFound` for a page that is not a `deleted_page`.
        """
        tree = await self._tree(hub_id)
        by_id = {entry.page.id: entry for entry in await self._deleted(hub_id, tree)}
        if page_id not in by_id:
            raise PageNotFound()

        def grown(entry: DeletedPage) -> DeletedTree:
            return DeletedTree(
                deleted=entry,
                child_pages=[
                    grown(child)
                    for child in sorted(by_id.values(), key=lambda child: child.page.title)
                    if child.page.parent_id == entry.page.id and child.deletion.id == entry.deletion.id
                ],
            )

        return grown(by_id[page_id])

    async def restore_deleted(self, hub_id: UUID, page_id: UUID) -> Page:
        """Bring back the deleted page with every page under it of the same deletion, whoever created those.

        The rest of its deletion stays deleted, and so does a page under it deleted
        earlier, on its own. If the page's parent is deleted, the page comes back at
        the top of the hub. The deletion goes once no page is left in it. Each page that
        comes back answers from its current version at once, and indexing work is written
        for its newest version, and its attachments', that is not current.
        `PageNotFound` for a page that is not a `deleted_page`, one whose time to be
        restored has passed included.

        It holds the hub's tree, as a move does, so that the page's parent is not deleted
        between finding it in view and bringing the page back under it.
        """
        await self._hold_tree_of(hub_id)
        entry = await self.deleted_page(hub_id, page_id)
        tree = await self._tree(hub_id)
        # Restoring is not a change of the page: it keeps its place among the recently changed.
        values: dict = {"deletion_id": None, "updated_at": Page.updated_at}
        coming_back = Page.id.in_(_comes_back_with(page_id, tree))
        await self._session.execute(update(Page).where(coming_back).values(**values))
        await queue_the_newest(self._session, pages=coming_back, attachments=coming_back, at=self._now())
        if entry.parent_is_deleted:
            await self._session.execute(update(Page).where(Page.id == page_id).values(parent_id=None, **values))
        if await self._session.scalar(select(Page.id).where(Page.deletion_id == entry.deletion.id).limit(1)) is None:
            await self._session.execute(delete(Deletion).where(Deletion.id == entry.deletion.id))
        await self._session.commit()
        return await self.get(hub_id, page_id)

    async def _deleted(self, hub_id: UUID, tree: _Tree) -> list[DeletedPage]:
        """Every deleted page of the hub that can still be restored, the pages that went with another included."""
        pages = await self._session.scalars(
            select(Page)
            .join(Deletion, Deletion.id == Page.deletion_id)
            .options(selectinload(Page.deletion).selectinload(Deletion.deleted_by), selectinload(Page.attachments))
            .where(Page.hub_id == hub_id, Deletion.restorable_until > self._now())
            .order_by(Deletion.deleted_at.desc(), Page.title)
            .execution_options(populate_existing=True)
        )
        # The pages above a page in its deletion are of the same deletion, so they are among these.
        by_id = {page.id: page for page in pages}
        return [
            DeletedPage(
                page=page,
                deletion=page.deletion,
                pages_under=len(_comes_back_with(page.id, tree)) - 1,
                parent_is_deleted=_parent_is_deleted(page.id, tree),
                deleted_with=by_id[above[-1]] if (above := _above_in_its_deletion(page.id, tree)) else None,
            )
            for page in by_id.values()
        ]

    # ----- implementation -----

    async def _erase_past_their_time(self) -> None:
        """Erase for good every deleted page of the wiki whose time to be restored has passed, archived hubs included.

        A page under an erased page that is not erased with it, one of a deletion with
        time left, is made a top-level page first, still deleted: this happens only
        after the period was shortened between two deletions. The rows are deleted and committed
        first, the foreign keys' ON DELETE CASCADE taking versions, attachments and
        passages along; the attachments' bytes are erased afterwards, as deferred work.
        Storage failing does not undo or fail anything: bytes that could not be erased
        are logged and stay behind in storage, where nothing refers to them.
        """
        # Every hub's, whoever asks: as upkeep (course_work.database).
        async with upkeep(self._session):
            past_their_time = select(Deletion.id).where(Deletion.restorable_until <= self._now())
            erased = list(await self._session.scalars(select(Page.id).where(Page.deletion_id.in_(past_their_time))))
            if erased:
                await self._session.execute(
                    update(Page)
                    .where(Page.parent_id.in_(erased), Page.id.not_in(erased))
                    .values(parent_id=None, updated_at=Page.updated_at)
                )
            erased_bytes = await self._attachments.bytes_under(erased)
            await self._session.execute(delete(Page).where(Page.id.in_(erased)))
            await self._session.execute(delete(Deletion).where(Deletion.id.in_(past_their_time)))
            await self._session.commit()

        self._attachments.erase_later(erased_bytes)

    async def _tree(self, hub_id: UUID) -> _Tree:
        """Every page of the hub, deleted or not: its parent and its deletion, by its id."""
        rows = await self._session.execute(
            select(Page.id, Page.parent_id, Page.deletion_id).where(Page.hub_id == hub_id)
        )
        return {page_id: _InTree(parent_id, deletion_id) for page_id, parent_id, deletion_id in rows}

    async def _exists(self, hub_id: UUID, page_id: UUID) -> bool:
        found = await self._session.scalar(
            select(Page.id).where(Page.id == page_id, Page.hub_id == hub_id, _IN_VIEW)
        )
        return found is not None

    async def _require(self, hub_id: UUID, page_id: UUID) -> None:
        if not await self._exists(hub_id, page_id):
            raise PageNotFound()

    async def _hold_tree_of(self, hub_id: UUID) -> None:
        """Hold the hub's tree until this transaction ends; whoever holds it already is waited for."""
        key = func.hashtextextended(f"page tree of hub {hub_id}", 0)
        await self._session.execute(select(func.pg_advisory_xact_lock(key)))

    async def _is_under(self, page_id: UUID, ancestor_id: UUID) -> bool:
        """Whether `page_id` sits somewhere below `ancestor_id` in the tree."""
        seen: set[UUID] = set()
        current: UUID | None = page_id
        while current is not None and current not in seen:
            seen.add(current)
            current = await self._session.scalar(select(Page.parent_id).where(Page.id == current))
            if current == ancestor_id:
                return True
        return False

    async def _with_child_pages(self, page_id: UUID) -> list[UUID]:
        """The page's id followed by the ids of every page below it."""
        found = [page_id]
        layer = [page_id]
        while layer:
            layer = [
                child
                for child in await self._session.scalars(
                    select(Page.id).where(Page.parent_id.in_(layer))
                )
                if child not in found
            ]
            found.extend(layer)
        return found

    async def _append_version(self, page: Page, author: User) -> None:
        """Snapshot the page's title and content as its new, and only, latest version."""
        highest = await self._session.scalar(
            select(PageVersion.version_number)
            .where(PageVersion.page_id == page.id)
            .order_by(PageVersion.version_number.desc())
            .limit(1)
        )
        await self._session.execute(
            update(PageVersion)
            .where(PageVersion.page_id == page.id, PageVersion.is_latest.is_(True))
            .values(is_latest=False)
        )
        version = PageVersion(
            page_id=page.id,
            version_number=(highest or 0) + 1,
            title=page.title,
            content=page.content,
            created_by_id=author.id,
            is_latest=True,
        )
        # Committed with the version or not at all: a version is never without its indexing work (docs/adr/0013).
        self._session.add_all([version, IndexingWork(page_version=version, due_at=self._now())])

    async def _committed(self, hub_id: UUID, page_id: UUID) -> Page:
        """Commit a change to the page's text, with its indexing work, and return the page as stored."""
        await self._session.commit()
        return await self.get(hub_id, page_id)


class _InTree(NamedTuple):
    """Where a page stands in its hub as `Pages._tree` reads it."""

    parent_id: UUID | None
    deletion_id: UUID | None


# The pages of a hub, deleted or not, by page id.
_Tree = dict[UUID, _InTree]


def _comes_back_with(page_id: UUID, tree: _Tree) -> list[UUID]:
    """The deleted page and every page under it that it would bring back: those of the same deletion, reached through them."""
    deletion_id = tree[page_id].deletion_id
    found = [page_id]
    layer = [page_id]
    while layer:
        layer = [
            child
            for child, in_tree in tree.items()
            if in_tree.parent_id in layer and in_tree.deletion_id == deletion_id and child not in found
        ]
        found.extend(layer)
    return found


def _parent_is_deleted(page_id: UUID, tree: _Tree) -> bool:
    parent_id = tree[page_id].parent_id
    return parent_id is not None and tree[parent_id].deletion_id is not None


def _above_in_its_deletion(page_id: UUID, tree: _Tree) -> list[UUID]:
    """The pages above the deleted page that are of its deletion, nearest first; the last is the page that was deleted."""
    deletion_id = tree[page_id].deletion_id
    found: list[UUID] = []
    parent_id = tree[page_id].parent_id
    while parent_id is not None and tree[parent_id].deletion_id == deletion_id and parent_id not in found:
        found.append(parent_id)
        parent_id = tree[parent_id].parent_id
    return found
