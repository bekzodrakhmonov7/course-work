"""Pages: every rule about creating, saving, moving, restoring and deleting a page."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work.models import Attachment, Page, PageVersion, User
from course_work.services.search_index import SearchIndex

from ._content import sanitize_html

logger = logging.getLogger(__name__)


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


class Pages:
    """The pages of the wiki, as one request sees them.

    Rules kept here, and nowhere else:
      - content is stored sanitized to the content schema;
      - a page always has exactly one latest version; a save that changes
        neither title nor content writes nothing, and moving never writes a version;
      - pages of a hub form a tree: a page cannot go under itself or its child pages;
      - deleting a page deletes its child pages, and the rows go before the bytes.

    Every operation takes the hub and finds the page inside it, raising
    `PageNotFound` otherwise. Refusals are `PageError`s (a `NotFound` one, or
    a broken rule); who may do what is the caller's business.

    Each writing operation commits the session it was given, which also commits
    whatever else the caller had pending in it, and then defers the follow-up
    work: erasing the bytes of deleted attachments and syncing the search index.

    Dependencies, handed in once:
      session       the request's database session
      search_index  told about every page whose text changed or went away
      storage       returns the attachment storage (`.delete_file(path)`);
                    looked up only when there are bytes to erase
      defer         `defer(func, *args)` runs `await func(*args)` after the
                    response is sent (FastAPI's `background_tasks.add_task`)
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        search_index: SearchIndex,
        storage: Callable[[], Any],
        defer: Callable[..., None],
    ):
        self._session = session
        self._search_index = search_index
        self._storage = storage
        self._defer = defer

    # ----- reading -----

    async def get(self, hub_id: UUID, page_id: UUID) -> Page:
        """The page as stored now, with its authors, attachments and latest version number."""
        page = await self._session.scalar(
            select(Page)
            .options(*_FOR_DISPLAY)
            .where(Page.id == page_id, Page.hub_id == hub_id)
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
            .where(Page.hub_id == hub_id)
            .order_by(Page.updated_at.desc())
            .execution_options(populate_existing=True)
        )
        return list(result)

    async def versions(self, hub_id: UUID, page_id: UUID) -> list[PageVersion]:
        """The page's versions, newest first."""
        await self._require(hub_id, page_id)
        result = await self._session.scalars(
            select(PageVersion)
            .options(selectinload(PageVersion.created_by))
            .where(PageVersion.page_id == page_id)
            .order_by(PageVersion.version_number.desc())
            .execution_options(populate_existing=True)
        )
        return list(result)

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

        Adds a version only if the title or the sanitized content differs from
        what is stored; otherwise nothing is written and the page is returned as is.
        """
        page = await self.get(hub_id, page_id)
        new_title = page.title if title is None else title
        new_content = page.content if content is None else sanitize_html(content)
        if (new_title, new_content) == (page.title, page.content):
            return page

        page.title = new_title
        page.content = new_content
        page.updated_by_id = editor.id
        await self._append_version(page, editor)
        return await self._committed(hub_id, page.id)

    async def move(self, hub_id: UUID, page_id: UUID, parent_id: UUID | None) -> Page:
        """Put the page under `parent_id`, or at the top of the hub for None.

        A page's place is not part of its text: no version is added and the
        search index is not told.
        """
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

        page.title = version.title
        page.content = version.content
        page.updated_by_id = editor.id
        await self._append_version(page, editor)
        return await self._committed(hub_id, page.id)

    async def delete(self, hub_id: UUID, page_id: UUID) -> None:
        """Delete the page with its child pages, and every version and attachment under them.

        The rows are deleted and committed first; the attachments' bytes are
        erased afterwards, as deferred work. Storage failing, or not being
        configured, does not undo or fail the delete: bytes that could not be
        erased are logged and stay behind in storage, where nothing refers to them.
        """
        await self._require(hub_id, page_id)
        doomed = await self._with_child_pages(page_id)
        paths = list(
            await self._session.scalars(
                select(Attachment.storage_path).where(Attachment.page_id.in_(doomed))
            )
        )

        # The foreign keys' ON DELETE CASCADE takes the child pages, versions,
        # attachments and passages along.
        await self._session.execute(delete(Page).where(Page.id == page_id))
        await self._session.commit()

        # Erasing goes first: deferred work stops at the first error, and
        # `_erase_bytes` never raises, while a sync can.
        if paths:
            self._defer(_erase_bytes, self._storage, paths)
        for gone in doomed:
            self._defer(self._search_index.sync_page, gone)

    # ----- implementation -----

    async def _exists(self, hub_id: UUID, page_id: UUID) -> bool:
        found = await self._session.scalar(
            select(Page.id).where(Page.id == page_id, Page.hub_id == hub_id)
        )
        return found is not None

    async def _require(self, hub_id: UUID, page_id: UUID) -> None:
        if not await self._exists(hub_id, page_id):
            raise PageNotFound()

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
        self._session.add(
            PageVersion(
                page_id=page.id,
                version_number=(highest or 0) + 1,
                title=page.title,
                content=page.content,
                created_by_id=author.id,
                is_latest=True,
            )
        )

    async def _committed(self, hub_id: UUID, page_id: UUID) -> Page:
        """Commit a change to the page's text, tell the search index, and return the page as stored."""
        await self._session.commit()
        self._defer(self._search_index.sync_page, page_id)
        return await self.get(hub_id, page_id)


async def _erase_bytes(storage: Callable[[], Any], paths: list[str]) -> None:
    """Erase the bytes of attachments whose rows are already gone. Never raises: what is left is logged."""
    try:
        service = storage()
    except Exception as error:
        logger.warning(
            "Pages: storage unavailable (%s); the bytes of %d attachments are left behind: %s",
            error, len(paths), paths,
        )
        return
    left = []
    for path in paths:
        try:
            await service.delete_file(path)
        except Exception:
            left.append(path)
    if left:
        logger.warning(
            "Pages: the bytes of %d attachments could not be erased and are left behind: %s",
            len(left), left,
        )
