"""Attachments: every rule about adding, reading and deleting the attachments of a page."""

from __future__ import annotations

import io
import logging
import unicodedata
import uuid
import zipfile
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Protocol, TypeVar
from uuid import UUID

import filetype
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Attachment, Page, User
from course_work.services.search_index import SearchIndex

from ._types import ACCEPTED_EXTENSIONS, MB, AttachmentType, attachment_type, extension_of

logger = logging.getLogger(__name__)

# The reasons a file is refused, in words an editor can act on.
NOT_ACCEPTED = f"This type of file is not accepted. Accepted: {', '.join(ACCEPTED_EXTENSIONS)}."
DOES_NOT_MATCH = "The content of this file does not match its name."
NAME_NOT_VALID = "This file name is not valid."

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


class FileNameNotValid(AttachmentError):
    """The file name cannot be an attachment's name. It is refused, never cleaned."""

    def __init__(self):
        super().__init__(NAME_NOT_VALID)


class UnsupportedType(AttachmentError):
    """The file name's extension tells no attachment type the wiki accepts."""

    def __init__(self, reason: str = NOT_ACCEPTED):
        super().__init__(reason)


class ContentMismatch(UnsupportedType):
    """The bytes are not of the attachment type the file name tells."""

    def __init__(self):
        super().__init__(DOES_NOT_MATCH)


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
class DoomedBytes:
    """The bytes of attachments about to be deleted. Only `Attachments` knows what is inside."""

    _paths: tuple[str, ...]


class Attachments:
    """The attachments of the wiki's pages, as one request sees them.

    Rules kept here, and nowhere else:
      - an attachment has a valid file name, whose extension tells an
        accepted attachment type; it is within that type's size limit, and
        its bytes are what the extension says. The Content-Type an upload
        declares plays no part. The attachment types (`ATTACHMENT_TYPES`) are
        the one table of what may be an attachment. Which of them have text
        to search is not kept there: the search index's extractor knows what
        it can read, and an attachment it cannot read simply has no passages;
      - an attachment never exists without its bytes: adding stores the bytes
        before the row, deleting removes the row before the bytes. Bytes may
        outlive their row (they are logged, and nothing refers to them);
        a row never outlives its bytes;
      - where the bytes of an attachment are kept in storage: under a path
        made of ids, never of the filename.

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
        """The attachment's bytes, whole."""
        return await self._download(await self._find(hub_id, page_id, attachment_id))

    # ----- writing -----

    async def add(
        self,
        hub_id: UUID,
        page_id: UUID,
        author: User,
        filename: str | None,
        data: bytes,
    ) -> Attachment:
        """Attach `data` to the page under `filename`, trimmed.

        The name must be valid (`FileNameNotValid`), its extension must tell an
        accepted attachment type (`UnsupportedType`), and the bytes must be what
        the extension says (`ContentMismatch`), checked in that order so that
        one file gets one reason. The name is never cleaned or replaced.

        The bytes are stored first. If storage fails, `StorageFailed` is raised
        and nothing was added; if the row then cannot be written, the bytes
        are erased again and the database's error is raised as it is.
        """
        await self._require_page(hub_id, page_id)
        filename = _valid_name(filename)
        kind = _accepted(filename, data)

        attachment_id = uuid.uuid4()
        path = f"{hub_id}/{page_id}/{attachment_id}"
        await self._from_storage(
            lambda storage: storage.upload_file(path, data),
            "Failed to store file in storage",
            attachment_id,
        )

        attachment = Attachment(
            id=attachment_id,
            page_id=page_id,
            filename=filename,
            content_type=kind.content_type,
            file_size=len(data),
            storage_path=path,
            created_by_id=author.id,
        )
        self._session.add(attachment)
        try:
            await self._session.commit()
        except Exception:
            await self._session.rollback()
            await _erase_bytes(self._storage, [path])
            raise
        await self._session.refresh(attachment)
        self._defer(self._search_index.sync_attachment, attachment.id)
        return attachment

    async def delete(self, hub_id: UUID, page_id: UUID, attachment_id: UUID) -> None:
        """Delete the attachment.

        The row is deleted and committed first; the bytes are erased
        afterwards, as deferred work. Storage failing does not undo or fail the
        delete: bytes that could not be erased are logged and stay behind in
        storage, where nothing refers to them.
        """
        attachment = await self._find(hub_id, page_id, attachment_id)
        doomed = DoomedBytes((attachment.storage_path,))
        await self._session.delete(attachment)
        await self._session.commit()

        self.erase_later(doomed)
        self._defer(self._search_index.sync_attachment, attachment_id)

    # ----- for whoever deletes pages -----

    async def bytes_under(self, page_ids: Iterable[UUID]) -> DoomedBytes:
        """The bytes of every attachment on these pages. Ask while the rows are still there."""
        paths = await self._session.scalars(
            select(Attachment.storage_path).where(Attachment.page_id.in_(list(page_ids)))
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

    async def _download(self, attachment: Attachment) -> Download:
        data = await self._from_storage(
            lambda storage: storage.download_file(attachment.storage_path),
            "Failed to retrieve file from storage",
            attachment.id,
        )
        return Download(
            filename=attachment.filename,
            content_type=attachment.content_type or "application/octet-stream",
            data=data,
        )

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
            select(Attachment).where(
                Attachment.id == attachment_id, Attachment.page_id == page_id
            )
        )
        if attachment is None:
            raise AttachmentNotFound()
        return attachment


def _accepted(filename: str, data: bytes) -> AttachmentType:
    """The attachment type of a file named `filename` holding `data`; refuses what the wiki does not accept."""
    kind = attachment_type(filename)
    if kind is None:
        raise UnsupportedType()
    if len(data) > kind.max_bytes:
        raise TooLarge(
            f"File too large ({len(data)} bytes). "
            f"Maximum size for this file type is {kind.max_bytes // MB} MB."
        )
    if not _holds(kind, data):
        raise ContentMismatch()
    return kind


def _holds(kind: AttachmentType, data: bytes) -> bool:
    """Whether `data` is content of the attachment type `kind`."""
    if kind.is_text:
        return _is_plain_text(data)
    if kind.archive_folder is not None:
        return _is_office_file(data, kind.archive_folder)
    seen = filetype.guess(data[:4096])
    return seen is not None and seen.mime == kind.content_type


# How HTML, XML and SVG open, by the patterns a browser sniffs markup by (WHATWG
# MIME Sniffing, "rules for identifying an unknown MIME type"), with SVG added.
# Each but "<?xml" counts only when a space, a line break, ">" or "/" follows.
_MARKUP_OPENINGS = (
    "<!doctype html", "<html", "<head", "<script", "<iframe", "<h1", "<div", "<font",
    "<table", "<a", "<style", "<title", "<b", "<body", "<br", "<p", "<!--", "<svg",
)
_AFTER_A_TAG = (" ", "\t", "\n", "\r", "\f", ">", "/")


def _is_plain_text(data: bytes) -> bool:
    """Whether `data` is text as the text types hold it: UTF-8, no NUL byte, not markup.

    A leading byte-order mark is allowed. Nothing else is parsed: JSON or YAML
    that is not well-formed is still text.
    """
    if b"\x00" in data:
        return False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    start = text.lstrip(" \t\n\r\f")[:32].lower()
    if start.startswith("<?xml"):
        return False
    return not any(
        start.startswith(opening) and start[len(opening):len(opening) + 1] in _AFTER_A_TAG
        for opening in _MARKUP_OPENINGS
    )


def _is_office_file(data: bytes, folder: str) -> bool:
    """Whether `data` is a ZIP archive holding `folder`, as a Word, Excel or PowerPoint file of that kind does.

    Only the archive's directory is read; nothing is unpacked.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return any(name.startswith(folder) for name in archive.namelist())
    except (zipfile.BadZipFile, EOFError, OSError, ValueError):
        # Whatever a broken archive makes the reader raise, it is not the file its name says.
        return False


def _valid_name(raw: str | None) -> str:
    """The name an attachment is kept under: `raw` trimmed, if it is a valid file name.

    The name is shown to readers and sent in the Content-Disposition header.
    It is never part of a path in storage. A name that is not valid is
    refused (`FileNameNotValid`): one that, trimmed, is empty, has no
    extension, is longer than 255 characters, or holds a path separator or a
    control character.
    """
    name = (raw or "").strip()
    if (
        not extension_of(name)
        or len(name) > 255
        or any(c in "/\\" or unicodedata.category(c) == "Cc" for c in name)
    ):
        raise FileNameNotValid()
    return name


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
