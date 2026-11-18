"""Attachments: every rule about adding, reading and deleting the attachments of a page."""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol, TypeVar
from uuid import UUID

import filetype
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from course_work.models import Attachment, AttachmentVersion, Page, User
from course_work.services.search_index import SearchIndex

from ._names import folded, numbered, with_version
from ._types import MB, AttachmentType, accepted_types, attachment_type, normalized

logger = logging.getLogger(__name__)

_T = TypeVar("_T")

class Storage(Protocol):
    """Where the bytes of attachments are kept, each under a path. Any method may raise."""

    async def upload_file(self, path: str, content: bytes) -> None: ...

    async def download_file(self, path: str) -> bytes: ...

    async def delete_file(self, path: str) -> None: ...


class AttachmentError(Exception):
    """An attachment operation was refused. `str()` of it is a message fit to show the user."""


class NotFound(AttachmentError):
    """What the operation names does not exist where it was looked for."""


class PageNotFound(NotFound):
    def __init__(self):
        super().__init__("Page not found")


class AttachmentNotFound(NotFound):
    def __init__(self):
        super().__init__("Attachment not found")


class AttachmentVersionNotFound(NotFound):
    def __init__(self):
        super().__init__("Attachment version not found")


class UnsupportedType(AttachmentError):
    """The bytes are not of an attachment type the wiki accepts."""


class ContentMismatch(UnsupportedType):
    """The bytes are not of the attachment type they were declared to be."""


class TooLarge(AttachmentError):
    """The bytes exceed the size limit of their attachment type, or the request
    declares more than any attachment could need."""


class StorageFailed(AttachmentError):
    """Storage did not do what the operation needed. Nothing was changed."""


@dataclass(frozen=True)
class Download:
    """An attachment's bytes, with the name and content type to hand them over under."""

    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True)
class ListedVersion:
    """An attachment version as the list of an attachment's versions shows it."""

    version_number: int
    file_size: int
    uploaded_by_name: str | None
    """The uploader's name, their email address when they have no name; None when that user is gone."""
    created_at: datetime
    is_current: bool


@dataclass(frozen=True)
class DoomedBytes:
    """The bytes of attachments about to be deleted. Only `Attachments` knows what is inside."""

    _paths: tuple[str, ...]


class Attachments:
    """The attachments of the wiki's pages, as one request sees them.

    Rules kept here, and nowhere else:
      - an attachment is of an accepted attachment type, within that type's
        size limit, and its bytes are what their declared type says. The
        attachment types (`ATTACHMENT_TYPES`) are the one table of what may
        be an attachment. Which of them have text to search is not kept
        there: the search index's extractor knows what it can read, and an
        attachment it cannot read simply has no passages;
      - an attachment never exists without its bytes: adding stores the bytes
        before the row, deleting removes the row before the bytes. Bytes may
        outlive their row (they are logged, and nothing refers to them);
        a row never outlives its bytes;
      - where the bytes of an attachment are kept in storage: under a path
        made of ids, never of the filename;
      - an attachment is kept as numbered attachment versions, counted from 1,
        and points at its current one; a version is never changed and goes
        only with its attachment. Each version's bytes have a path of their
        own, which names the version. What is said of an attachment's type,
        size and bytes is said of its current version;
      - no two attachments of one page have the same name, compared trimmed
        and folded to one letter case.

    Every operation takes the hub and the page and finds the
    page inside the hub, and the attachment on the page, raising `PageNotFound`
    or `AttachmentNotFound` otherwise. Refusals are `AttachmentError`s; who may
    do what is the caller's business.

    `add` and `delete` commit the session they were given, which also commits
    whatever else the caller had pending in it, and then defer the follow-up
    work: erasing bytes and syncing the search index.

    Dependencies, handed in once:
      session       the request's database session
      search_index  told about every attachment added or deleted
      storage       the attachment storage (a `Storage`)
      defer         `defer(func, *args)` runs `await func(*args)` after the
                    response is sent (FastAPI's `background_tasks.add_task`)
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        search_index: SearchIndex,
        storage: Storage,
        defer: Callable[..., None],
    ):
        self._session = session
        self._search_index = search_index
        self._storage = storage
        self._defer = defer

    # ----- reading -----

    async def of_page(self, hub_id: UUID, page_id: UUID) -> list[Attachment]:
        """The page's attachments, newest first."""
        await self._require_page(hub_id, page_id)
        result = await self._session.scalars(
            select(Attachment)
            .where(Attachment.page_id == page_id)
            .order_by(Attachment.created_at.desc())
        )
        return list(result)

    async def read(self, hub_id: UUID, page_id: UUID, attachment_id: UUID) -> Download:
        """The bytes of the attachment's current version, whole, under the attachment's name."""
        attachment = await self._find(hub_id, page_id, attachment_id)
        return await self._download(attachment.id, attachment.storage_path, attachment.content_type, attachment.filename)

    async def versions(self, hub_id: UUID, page_id: UUID, attachment_id: UUID) -> list[ListedVersion]:
        """The attachment's versions, newest first."""
        attachment = await self._find(hub_id, page_id, attachment_id)
        uploader = aliased(User)
        rows = await self._session.execute(
            select(
                AttachmentVersion.id,
                AttachmentVersion.version_number,
                AttachmentVersion.file_size,
                func.coalesce(uploader.full_name, uploader.email),
                AttachmentVersion.created_at,
            )
            .outerjoin(uploader, uploader.id == AttachmentVersion.created_by_id)
            .where(AttachmentVersion.attachment_id == attachment.id)
            .order_by(AttachmentVersion.version_number.desc())
        )
        return [
            ListedVersion(number, size, uploaded_by, created_at, is_current=version_id == attachment.current_version_id)
            for version_id, number, size, uploaded_by, created_at in rows
        ]

    async def read_version(self, hub_id: UUID, page_id: UUID, attachment_id: UUID, number: int) -> Download:
        """The bytes of one version, whole, under the attachment's name with the version's number in it."""
        attachment = await self._find(hub_id, page_id, attachment_id)
        version = await self._session.scalar(
            select(AttachmentVersion).where(
                AttachmentVersion.attachment_id == attachment.id, AttachmentVersion.version_number == number
            )
        )
        if version is None:
            raise AttachmentVersionNotFound()
        return await self._download(
            attachment.id, version.storage_path, version.content_type, with_version(attachment.filename, number)
        )

    # ----- writing -----

    async def add(
        self,
        hub_id: UUID,
        page_id: UUID,
        author: User,
        filename: str | None,
        content_type: str | None,
        data: bytes,
    ) -> Attachment:
        """Attach `data` to the page.

        `content_type` is what the bytes are declared to be; it must name an
        accepted attachment type, and for types with a signature the bytes
        must bear it. `filename` is kept without directories or control
        characters ("unnamed_file" if nothing is left), and numbered when the
        page already has an attachment of that name (see `_free_name`). The
        attachment has one version, which is current.

        The bytes are stored first. If storage fails, `StorageFailed` is raised
        and nothing was added; if the row then cannot be written, the bytes
        are erased again and the database's error is raised as it is.
        """
        await self._require_page(hub_id, page_id)
        kind = _accepted(content_type, data)
        filename = _safe_filename(filename)

        filename = await self._free_name(page_id, filename)

        attachment_id, version_id = uuid.uuid4(), uuid.uuid4()
        path = f"{hub_id}/{page_id}/{version_id}"
        await self._from_storage(
            lambda storage: storage.upload_file(path, data),
            "Failed to store file in storage",
            attachment_id,
        )

        try:
            # The attachment first: its version names it. The attachment's pointer
            # to the version is checked at commit.
            attachment = Attachment(
                id=attachment_id,
                page_id=page_id,
                filename=filename,
                folded_name=folded(filename),
                current_version_id=version_id,
                created_by_id=author.id,
            )
            self._session.add(attachment)
            await self._session.flush()
            self._session.add(
                AttachmentVersion(
                    id=version_id,
                    attachment_id=attachment_id,
                    version_number=1,
                    content_type=kind.content_type,
                    file_size=len(data),
                    storage_path=path,
                    created_by_id=author.id,
                )
            )
            await self._session.commit()
        except Exception:
            await self._session.rollback()
            await _erase_bytes(self._storage, [path])
            raise
        await self._session.refresh(attachment)
        self._defer(self._search_index.sync_attachment, attachment.id)
        return attachment

    async def delete(self, hub_id: UUID, page_id: UUID, attachment_id: UUID) -> None:
        """Delete the attachment with every version; there is no deleting one version.

        The rows, the passages of every version among them, are deleted and committed first; the bytes are erased
        afterwards, as deferred work. Storage failing does not undo or fail the
        delete: bytes that could not be erased are logged and stay behind in
        storage, where nothing refers to them.
        """
        attachment = await self._find(hub_id, page_id, attachment_id)
        doomed = DoomedBytes(
            tuple(
                await self._session.scalars(
                    select(AttachmentVersion.storage_path).where(AttachmentVersion.attachment_id == attachment.id)
                )
            )
        )
        # Its versions and their passages go with it, by the foreign keys' ON DELETE CASCADE.
        await self._session.delete(attachment)
        await self._session.commit()

        self.erase_later(doomed)
        self._defer(self._search_index.sync_attachment, attachment_id)

    # ----- for whoever deletes pages -----

    async def bytes_under(self, page_ids: Iterable[UUID]) -> DoomedBytes:
        """The bytes of every version of every attachment on these pages. Ask while the rows are still there."""
        paths = await self._session.scalars(
            select(AttachmentVersion.storage_path)
            .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
            .where(Attachment.page_id.in_(list(page_ids)))
        )
        return DoomedBytes(tuple(paths))

    def erase_later(self, doomed: DoomedBytes) -> None:
        """Erase these bytes as deferred work. Call once the rows are deleted and committed.

        Erasing never raises, so deferred work queued after it still runs;
        bytes that could not be erased are logged. Defers nothing when there
        are no bytes to erase.
        """
        if doomed._paths:
            self._defer(_erase_bytes, self._storage, list(doomed._paths))

    # ----- implementation -----

    async def _download(self, attachment_id: UUID, path: str, content_type: str, filename: str) -> Download:
        data = await self._from_storage(
            lambda storage: storage.download_file(path),
            "Failed to retrieve file from storage",
            attachment_id,
        )
        return Download(
            filename=_safe_filename(filename),
            content_type=content_type or "application/octet-stream",
            data=data,
        )

    async def _free_name(self, page_id: UUID, filename: str) -> str:
        """`filename`, or, when the page already has an attachment of that name in any letter case,
        the first of "name (2).ext", "name (3).ext", ... that it has not.

        shortcut: until uploading the same name adds an attachment version, an upload of a name the
        page has becomes an attachment of its own under a numbered name, as the migration that
        brought attachment versions numbered the attachments of one name it found; two such uploads
        arriving together may still both pick one name, and the second is refused by the database.
        """
        taken = set(await self._session.scalars(select(Attachment.folded_name).where(Attachment.page_id == page_id)))
        name, number = filename, 1
        while folded(name) in taken:
            number += 1
            name = numbered(filename, number)
        return name

    async def _from_storage(
        self,
        ask: Callable[[Storage], Awaitable[_T]],
        refusal: str,
        attachment_id: UUID,
    ) -> _T:
        """What storage answers to `ask`; `StorageFailed(refusal)` if it fails."""
        try:
            return await ask(self._storage)
        except Exception as error:
            logger.error(
                "Attachments: %s (attachment %s): %s: %s",
                refusal, attachment_id, type(error).__name__, error,
            )
            raise StorageFailed(refusal) from error

    async def _require_page(self, hub_id: UUID, page_id: UUID) -> None:
        found = await self._session.scalar(
            select(Page.id).where(Page.id == page_id, Page.hub_id == hub_id)
        )
        if found is None:
            raise PageNotFound()

    async def _find(self, hub_id: UUID, page_id: UUID, attachment_id: UUID) -> Attachment:
        await self._require_page(hub_id, page_id)
        attachment = await self._session.scalar(
            select(Attachment)
            .where(Attachment.id == attachment_id, Attachment.page_id == page_id)
            # The session may hold this attachment from before a new version; read it afresh.
            .execution_options(populate_existing=True)
        )
        if attachment is None:
            raise AttachmentNotFound()
        return attachment


def _accepted(content_type: str | None, data: bytes) -> AttachmentType:
    """The attachment type of `data`, declared as `content_type`; refuses what the wiki does not accept."""
    kind = attachment_type(content_type)
    if kind is None:
        declared = normalized(content_type) or "application/octet-stream"
        raise UnsupportedType(f"Unsupported file type: {declared}. Allowed types: {accepted_types()}.")
    if len(data) > kind.max_bytes:
        raise TooLarge(
            f"File too large ({len(data)} bytes). "
            f"Maximum size for this file type is {kind.max_bytes // MB} MB."
        )
    if kind.has_signature:
        # A declared type is only a claim; the first bytes show what the content is.
        seen = filetype.guess(data[:4096])
        if seen is None or seen.mime != kind.content_type:
            raise ContentMismatch(
                f"File content does not match declared type '{kind.content_type}'. "
                "The file may be corrupted, mislabeled, or the Content-Type header was spoofed."
            )
    return kind


def _safe_filename(raw: str | None) -> str:
    """The name to keep an attachment under: no directories and no control characters.

    The name is shown to readers and sent in the Content-Disposition header.
    It is never part of a path in storage.
    """
    if not raw:
        return "unnamed_file"
    name = Path(raw).name
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    if not name or name in (".", ".."):
        return "unnamed_file"
    return name[:255]


async def _erase_bytes(storage: Storage, paths: list[str]) -> None:
    """Erase the bytes of attachments whose rows are already gone. Never raises: what is left is logged."""
    left = []
    for path in paths:
        try:
            await storage.delete_file(path)
        except Exception:
            left.append(path)
    if left:
        logger.warning(
            "Attachments: the bytes of %d attachments could not be erased and are left behind: %s",
            len(left), left,
        )
