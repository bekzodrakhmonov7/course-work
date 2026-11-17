"""Attachments: every rule about adding, reading and deleting the attachments of a page."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar
from uuid import UUID

import filetype
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Attachment, Page, User
from course_work.services.search_index import SearchIndex

from ._types import MB, AttachmentType, accepted_types, attachment_type, is_image, normalized

logger = logging.getLogger(__name__)

_T = TypeVar("_T")

SHORTEST_SIGNED_LINK_SECONDS = 60
LONGEST_SIGNED_LINK_SECONDS = 3600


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


class UnsupportedType(AttachmentError):
    """The bytes are not of an attachment type the wiki accepts."""


class ContentMismatch(UnsupportedType):
    """The bytes are not of the attachment type they were declared to be."""


class TooLarge(AttachmentError):
    """The bytes exceed the size limit of their attachment type, or the request
    declares more than any attachment could need."""


class InvalidExpiry(AttachmentError):
    """A signed link was asked to last less than a minute or more than an hour."""

    def __init__(self):
        super().__init__(
            f"expires_in must be between {SHORTEST_SIGNED_LINK_SECONDS} "
            f"and {LONGEST_SIGNED_LINK_SECONDS} seconds"
        )


class NotAnImage(AttachmentError):
    """A signed link was asked for an attachment that is not an image."""

    def __init__(self):
        super().__init__("A signed link is made for images only; other attachments are downloaded")


class SignedLinkRefused(AttachmentError):
    """A signed link has expired, or was not signed by this wiki."""

    def __init__(self):
        super().__init__("This link has expired or is not valid")


class StorageFailed(AttachmentError):
    """Storage did not do what the operation needed. Nothing was changed."""


@dataclass(frozen=True)
class SignedLink:
    """Leave to fetch the bytes of one image attachment, with no session, until it expires.

    The three values together are the link. How they are written into a URL is
    up to whoever serves it; `Attachments.read_signed` takes them back.
    """

    attachment_id: UUID
    expires_at: int
    """Seconds since the epoch."""
    signature: str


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
      - a signed link is the wiki's own: made for an image only, to last
        between a minute and an hour, signed here and checked here. It names
        the attachment, so it stops working the moment the attachment is
        deleted (docs/adr/0003).

    Every operation but `read_signed` takes the hub and the page and finds the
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
      signing_key   the secret signed links are signed with
      defer         `defer(func, *args)` runs `await func(*args)` after the
                    response is sent (FastAPI's `background_tasks.add_task`)
      now           the time in seconds since the epoch; tests move it
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        search_index: SearchIndex,
        storage: Storage,
        signing_key: bytes,
        defer: Callable[..., None],
        now: Callable[[], float] = time.time,
    ):
        self._session = session
        self._search_index = search_index
        self._storage = storage
        self._signing_key = signing_key
        self._defer = defer
        self._now = now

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

    async def signed_link(
        self, hub_id: UUID, page_id: UUID, attachment_id: UUID, expires_in: int = 900
    ) -> SignedLink:
        """A signed link to the image's bytes that stops working after `expires_in` seconds.

        Refused with `NotAnImage` for any other attachment: a signed link is
        opened by the browser as it is, and only an image is safe to open so.
        """
        if not SHORTEST_SIGNED_LINK_SECONDS <= expires_in <= LONGEST_SIGNED_LINK_SECONDS:
            raise InvalidExpiry()
        attachment = await self._find(hub_id, page_id, attachment_id)
        if not is_image(attachment.content_type):
            raise NotAnImage()
        expires_at = int(self._now()) + expires_in
        return SignedLink(attachment.id, expires_at, self._signature(attachment.id, expires_at))

    async def read_signed(self, link: SignedLink) -> Download:
        """The bytes a signed link gives leave to fetch. The link is all that is asked for.

        Refused with `SignedLinkRefused` if the link has expired or any part of
        it is not what `signed_link` made, and with `AttachmentNotFound` if the
        attachment has been deleted since.
        """
        expected = self._signature(link.attachment_id, link.expires_at)
        if not hmac.compare_digest(link.signature.encode(), expected.encode()):
            raise SignedLinkRefused()
        if self._now() >= link.expires_at:
            raise SignedLinkRefused()
        attachment = await self._session.get(Attachment, link.attachment_id)
        if attachment is None:
            raise AttachmentNotFound()
        if not is_image(attachment.content_type):
            raise NotAnImage()
        return await self._download(attachment)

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
        content_type: str | None,
        data: bytes,
    ) -> Attachment:
        """Attach `data` to the page.

        `content_type` is what the bytes are declared to be; it must name an
        accepted attachment type, and for types with a signature the bytes
        must bear it. `filename` is kept without directories or control
        characters ("unnamed_file" if nothing is left).

        The bytes are stored first. If storage fails, `StorageFailed` is raised
        and nothing was added; if the row then cannot be written, the bytes
        are erased again and the database's error is raised as it is.
        """
        await self._require_page(hub_id, page_id)
        kind = _accepted(content_type, data)
        filename = _safe_filename(filename)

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

    def _signature(self, attachment_id: UUID, expires_at: int) -> str:
        message = f"{attachment_id}:{expires_at}".encode()
        return hmac.new(self._signing_key, message, hashlib.sha256).hexdigest()

    async def _download(self, attachment: Attachment) -> Download:
        data = await self._from_storage(
            lambda storage: storage.download_file(attachment.storage_path),
            "Failed to retrieve file from storage",
            attachment.id,
        )
        return Download(
            filename=_safe_filename(attachment.filename),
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
