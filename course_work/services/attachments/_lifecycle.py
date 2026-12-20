"""Attachments: every rule about adding, reading and deleting the attachments of a page."""

from __future__ import annotations

import io
import logging
import unicodedata
import uuid
import zipfile
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, TypeVar
from uuid import UUID

import filetype
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, with_expression

from course_work.models import VERSIONS_BEEN_CURRENT, Attachment, AttachmentVersion, IndexingWork, Page, User
from course_work.services.indexing_queue import make_room
from course_work.services.malware_scan import Flagged, NoVerdict

from ._limits import attachment_limits
from ._names import LONGEST_NAME, folded, with_version
from ._types import (
    ACCEPTED_EXTENSIONS,
    AttachmentLimits,
    AttachmentType,
    attachment_type,
    extension_of,
    is_image,
    is_searchable,
)

logger = logging.getLogger(__name__)

# The reasons a file is refused, in words an editor can act on.
NOT_ACCEPTED = f"This type of file is not accepted. Accepted: {', '.join(ACCEPTED_EXTENSIONS)}."
DOES_NOT_MATCH = "The content of this file does not match its name."
NAME_NOT_VALID = "This file name is not valid."
# The two refusals of the malware scan (docs/adr/0031). Neither names what the scanner reported: the security event
# does.
MALWARE_FLAGGED = "The malware scan flagged this file, so the wiki refuses it."
NOT_SCANNED = "This file could not be scanned for malware just now, so the wiki refuses it. Try again later."

_T = TypeVar("_T")

# How often an upload is tried when another upload of its name keeps being written first.
_ATTEMPTS = 5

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
    """The file is larger than the largest attachment, `megabytes`, or the request declares more than it could need;
    or, `when_unpacked`, a Word, Excel or PowerPoint file's archive declares members larger than `megabytes` in all."""

    def __init__(self, megabytes: int, *, when_unpacked: bool = False):
        too_large = "too large when unpacked" if when_unpacked else "too large"
        super().__init__(f"This file is {too_large}. The limit is {megabytes} MB.")


class StorageFailed(AttachmentError):
    """Storage did not do what the operation needed. Nothing was changed."""


class RefusedByTheMalwareScan(AttachmentError):
    """The malware scan did not pass the bytes, so they were not stored, or not handed over (docs/adr/0031).

    `version` is the stored version they are, None for an upload. Whoever answers the refusal records its security
    event; nothing of the scanner's is in the message.
    """

    def __init__(self, message: str, version: AttachmentVersion | None):
        super().__init__(message)
        self.version_id = version.id if version else None
        self.version_number = version.version_number if version else None
        self.attachment_id = version.attachment_id if version else None


class MalwareFlagged(RefusedByTheMalwareScan):
    """The malware scanner reported the bytes, under the name `signature`."""

    def __init__(self, signature: str, version: AttachmentVersion | None = None):
        super().__init__(MALWARE_FLAGGED, version)
        self.signature = signature


class NotScanned(RefusedByTheMalwareScan):
    """The malware scanner gave no verdict on the bytes: unscanned, they are refused."""

    def __init__(self, version: AttachmentVersion | None = None):
        super().__init__(NOT_SCANNED, version)


@dataclass(frozen=True)
class Download:
    """The bytes of one attachment version, with the name and content type to hand them over under."""

    version_id: UUID
    version_number: int
    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True)
class ListedVersion:
    """An attachment version as the list of an attachment's versions shows it."""

    id: UUID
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
      - an attachment has a valid file name, whose extension tells an
        accepted attachment type; it is no larger than the largest attachment,
        whatever its type, and its bytes are what the extension says. The Content-Type an upload
        declares plays no part. The attachment types (`ATTACHMENT_TYPES`) are
        the one table of what may be an attachment, and of which of them are
        searchable: the search index asks it (`is_searchable`), and an
        attachment of a type that is not searchable has no passages;
      - no bytes are stored, and none handed over, that the malware scan has not passed: the storage handed in
        scans them (`course_work.services.malware_scan`), and what it reports or cannot scan is refused here as
        `MalwareFlagged` or `NotScanned`, an upload leaving nothing behind (docs/adr/0031);
      - an attachment never exists without its bytes: adding stores the bytes
        before the row, deleting removes the row before the bytes. Bytes may
        outlive their row (they are logged, and nothing refers to them);
        a row never outlives its bytes;
      - where the bytes of an attachment are kept in storage: under a path
        made of ids, never of the filename;
      - an attachment is kept as numbered attachment versions, counted from 1,
        and points at its current one (docs/adr/0005); a version is never
        changed and goes only with its attachment. Each version's bytes have a
        path of their own, which names the version. What is said of an
        attachment's type, size and bytes is said of its current version, or
        of its newest while none is current;
      - a version of a searchable type is stored with its indexing work, in one
        transaction, and becomes current when the worker has indexed it
        (course_work.services.indexing); a version of a type that gives no
        passages is current as soon as it is stored, and has no work;
      - viewers are served the current version: they list and fetch only versions
        that have been current, and an attachment with none is not found for
        them. Editors and hub administrators list and fetch every version, which
        the caller says with `every_version`. The attachment's own bytes are its
        current version for everyone, or its newest for whoever is served every
        version while it has none;
      - no two attachments of one page have the same name, compared trimmed
        and folded to one letter case.

    Every operation takes the hub and the page and finds the
    page inside the hub, and the attachment on the page, raising `PageNotFound`
    or `AttachmentNotFound` otherwise. Refusals are `AttachmentError`s; who may
    do what is the caller's business.

    `add` and `delete` commit the session they were given, which also commits
    whatever else the caller had pending in it; `delete` then defers erasing the bytes.
    Nothing here extracts or embeds: the worker does.

    Dependencies, handed in once:
      session       the request's database session
      storage       the attachment storage (a `Storage`), behind the malware scan where the installation has one
      defer         `defer(func, *args)` runs `await func(*args)` after the
                    response is sent (FastAPI's `background_tasks.add_task`)
      now           the clock indexing work is made due by
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        storage: Storage,
        defer: Callable[..., None],
        now: Callable[[], datetime],
    ):
        self._session = session
        self._storage = storage
        self._defer = defer
        self._now = now

    # ----- reading -----

    async def of_page(self, hub_id: UUID, page_id: UUID, *, every_version: bool) -> list[Attachment]:
        """The page's attachments, newest first; without `every_version`, those with a current version,
        each counting the versions that have been current."""
        await self._require_page(hub_id, page_id)
        query = select(Attachment).where(Attachment.page_id == page_id).order_by(Attachment.created_at.desc())
        if not every_version:
            query = query.where(Attachment.current_version_id.is_not(None)).options(
                with_expression(Attachment.version_count, VERSIONS_BEEN_CURRENT)
            )
        return list(await self._session.scalars(query.execution_options(populate_existing=True)))

    async def read(self, hub_id: UUID, page_id: UUID, attachment_id: UUID, *, every_version: bool) -> Download:
        """The bytes of the attachment's current version, or with `every_version` of its newest while none is
        current, whole, under the attachment's name."""
        attachment = await self._find(hub_id, page_id, attachment_id, every_version=every_version)
        return await self._download(await self._shown_version(attachment), attachment.filename)

    async def versions(
        self, hub_id: UUID, page_id: UUID, attachment_id: UUID, *, every_version: bool
    ) -> list[ListedVersion]:
        """The attachment's versions, newest first; without `every_version`, those that have been current."""
        attachment = await self._find(hub_id, page_id, attachment_id, every_version=every_version)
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
            .where(AttachmentVersion.attachment_id == attachment.id, *_been_current(every_version))
            .order_by(AttachmentVersion.version_number.desc())
        )
        return [
            ListedVersion(
                version_id, number, size, uploaded_by, created_at, is_current=version_id == attachment.current_version_id
            )
            for version_id, number, size, uploaded_by, created_at in rows
        ]

    async def read_version(
        self, hub_id: UUID, page_id: UUID, attachment_id: UUID, number: int, *, every_version: bool
    ) -> Download:
        """The bytes of one version, whole, under the attachment's name with the version's number in it.

        Without `every_version`, a version that has not been current is not found.
        """
        attachment = await self._find(hub_id, page_id, attachment_id, every_version=every_version)
        version = await self._session.scalar(
            select(AttachmentVersion).where(
                AttachmentVersion.attachment_id == attachment.id,
                AttachmentVersion.version_number == number,
                *_been_current(every_version),
            )
        )
        if version is None:
            raise AttachmentVersionNotFound()
        return await self._download(version, with_version(attachment.filename, number))

    async def version(self, hub_id: UUID, page_id: UUID, attachment_id: UUID, version_id: UUID) -> AttachmentVersion:
        """One version of the attachment, by its id, whether or not it has been current."""
        attachment = await self._find(hub_id, page_id, attachment_id, every_version=True)
        version = await self._session.scalar(
            select(AttachmentVersion).where(
                AttachmentVersion.attachment_id == attachment.id, AttachmentVersion.id == version_id
            )
        )
        if version is None:
            raise AttachmentVersionNotFound()
        return version

    async def read_image_of_deleted_page(self, hub_id: UUID, page_id: UUID, attachment_id: UUID) -> Download:
        """The bytes of an image on a deleted page, whole; who may have them is the caller's business.

        A document on a deleted page is refused as on a page that does not exist. An image is current as
        soon as it is stored.
        """
        attachment = await self._find(hub_id, page_id, attachment_id, every_version=False, deleted=True)
        if not is_image(attachment.content_type):
            raise PageNotFound()
        return await self._download(await self._shown_version(attachment), attachment.filename)

    # ----- writing -----

    async def add(
        self,
        hub_id: UUID,
        page_id: UUID,
        author: User,
        filename: str | None,
        data: bytes,
    ) -> Attachment:
        """Attach `data` to the page under `filename`, trimmed, and return the attachment as this upload left
        it: its current version is the one this upload created, whatever upload commits after it.

        The name must be valid (`FileNameNotValid`), its extension must tell an
        accepted attachment type (`UnsupportedType`), the file must be no larger
        than the largest attachment (`TooLarge`), the bytes must be what the
        extension says (`ContentMismatch`), and a Word, Excel or PowerPoint file
        must not unpack to more than the limit on unpacked size (`TooLarge`),
        checked in that order so that one file gets one reason. The name is
        never cleaned or replaced. A file that passes them is scanned for malware
        as it is stored (`MalwareFlagged`, `NotScanned`).

        When the page has an attachment of that name, compared trimmed and
        folded (`folded`), the file becomes its next version, and the attachment
        takes the name as uploaded. Otherwise it is a new attachment with version
        1. Two uploads of one name arriving together are told apart by the unique
        constraints: the one that loses is tried again, and so becomes the next
        version. The version is current at once if its type gives no passages;
        otherwise it is written with its indexing work and becomes current once
        the worker has indexed it. The answer counts every version, so its
        `version_count` is the number of the version this upload created.

        The bytes are stored first, under a path of their own. If storage
        fails or the malware scan refuses them, nothing was added; if the rows
        then cannot be written, the bytes are erased again and the database's
        error is raised as it is.
        """
        await self._require_page(hub_id, page_id)
        filename = _valid_name(filename)
        # The limits in force now: a change holds for uploads after it.
        kind = _accepted(filename, data, await attachment_limits(self._session))
        # Before the bytes are stored: a refused upload leaves nothing behind.
        if is_searchable(kind.content_type):
            await make_room(self._session, hub_id, author.id)
        # Read now: a rollback before a retry expires `author`, and an expired object cannot load here.
        author_id = author.id

        version_id = uuid.uuid4()
        path = f"{hub_id}/{page_id}/{version_id}"
        await self._from_storage(
            lambda storage: storage.upload_file(path, data),
            "Failed to store file in storage",
            version_id,
        )

        try:
            for attempt in range(1, _ATTEMPTS + 1):
                try:
                    attachment = await self._write_version(
                        page_id,
                        filename,
                        AttachmentVersion(
                            id=version_id,
                            content_type=kind.content_type,
                            file_size=len(data),
                            storage_path=path,
                            created_by_id=author_id,
                        ),
                    )
                    # Read while the attachment is still locked: the answer names the version this upload
                    # created, though another upload may make a newer one current once this one commits.
                    await self._session.refresh(attachment)
                    await self._session.commit()
                    break
                except IntegrityError:
                    # Another upload of this name was written first; try again as a version of it.
                    await self._session.rollback()
                    if attempt == _ATTEMPTS:
                        raise
        except Exception:
            await self._session.rollback()
            await _erase_bytes(self._storage, [path])
            raise
        return attachment

    async def delete(self, hub_id: UUID, page_id: UUID, attachment_id: UUID) -> None:
        """Delete the attachment with every version; there is no deleting one version.

        The rows, the passages and the indexing work of every version among them, are deleted and committed
        first; the bytes are erased afterwards, as deferred work. Storage failing does not undo or fail the
        delete: bytes that could not be erased are logged and stay behind in
        storage, where nothing refers to them.
        """
        attachment = await self._find(hub_id, page_id, attachment_id, every_version=True)
        doomed = DoomedBytes(
            tuple(
                await self._session.scalars(
                    select(AttachmentVersion.storage_path).where(AttachmentVersion.attachment_id == attachment.id)
                )
            )
        )
        # Its versions, their passages and their work go with it, by the foreign keys' ON DELETE CASCADE.
        await self._session.delete(attachment)
        await self._session.commit()

        self.erase_later(doomed)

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

    async def _shown_version(self, attachment: Attachment) -> AttachmentVersion:
        """The version whose type, size and bytes the attachment shows: its current one, or its newest while it
        has none. Each version's bytes have a path of their own."""
        return await self._session.scalar(
            select(AttachmentVersion).where(
                AttachmentVersion.attachment_id == attachment.id,
                AttachmentVersion.storage_path == attachment.storage_path,
            )
        )

    async def _download(self, version: AttachmentVersion, filename: str) -> Download:
        data = await self._from_storage(
            lambda storage: storage.download_file(version.storage_path),
            "Failed to retrieve file from storage",
            version.attachment_id,
            version,
        )
        return Download(
            version_id=version.id,
            version_number=version.version_number,
            filename=filename,
            content_type=version.content_type or "application/octet-stream",
            data=data,
        )

    async def _write_version(self, page_id: UUID, filename: str, version: AttachmentVersion) -> Attachment:
        """Write `version` as the newest version of the page's attachment named `filename`, or of a new
        attachment of that name, numbering it, with its indexing work or as the current version; uncommitted.

        The attachment found is locked until the commit, so two versions of it are numbered one after
        the other. Two new attachments of one name are left to the unique constraint on the folded name,
        and so is the attachment's version number: either raises `IntegrityError`.
        """
        # A type that gives no passages has nothing to index: the version is current at once.
        current_at_once = not is_searchable(version.content_type)
        attachment = await self._session.scalar(
            select(Attachment)
            .where(Attachment.page_id == page_id, Attachment.folded_name == folded(filename))
            .with_for_update(of=Attachment)
            .execution_options(populate_existing=True)
        )
        if attachment is None:
            # The attachment first: its version names it. Its pointer to the version is checked at commit.
            attachment = Attachment(
                page_id=page_id,
                filename=filename,
                folded_name=folded(filename),
                current_version_id=version.id if current_at_once else None,
                created_by_id=version.created_by_id,
            )
            self._session.add(attachment)
            await self._session.flush()
            version.version_number = 1
        else:
            newest = await self._session.scalar(
                select(func.max(AttachmentVersion.version_number)).where(
                    AttachmentVersion.attachment_id == attachment.id
                )
            )
            version.version_number = (newest or 0) + 1
            attachment.filename = filename
            if current_at_once:
                attachment.current_version_id = version.id
        version.attachment_id = attachment.id
        version.has_been_current = current_at_once
        self._session.add(version)
        if not current_at_once:
            # Committed with the version or not at all: a version is never without its indexing work (docs/adr/0013).
            self._session.add(IndexingWork(attachment_version=version, due_at=self._now()))
        await self._session.flush()
        return attachment

    async def _from_storage(
        self,
        ask: Callable[[Storage], Awaitable[_T]],
        refusal: str,
        attachment_id: UUID,
        version: AttachmentVersion | None = None,
    ) -> _T:
        """What storage answers to `ask`; `StorageFailed(refusal)` if it fails, and the malware scan's refusal, of
        `version` when the bytes are a stored one's, if the scan in front of it does not pass the bytes."""
        try:
            return await ask(self._storage)
        except Flagged as flagged:
            raise MalwareFlagged(flagged.signature, version) from flagged
        except NoVerdict as no_verdict:
            logger.error("Attachments: %s (attachment %s): %s", refusal, attachment_id, no_verdict)
            raise NotScanned(version) from no_verdict
        except Exception as error:
            logger.error(
                "Attachments: %s (attachment %s): %s: %s",
                refusal, attachment_id, type(error).__name__, error,
            )
            raise StorageFailed(refusal) from error

    async def _require_page(self, hub_id: UUID, page_id: UUID, *, deleted: bool = False) -> None:
        # A deleted page is found as little as a page that does not exist, unless a deleted page is asked for.
        is_deleted = Page.deletion_id.is_not(None) if deleted else Page.deletion_id.is_(None)
        found = await self._session.scalar(
            select(Page.id).where(Page.id == page_id, Page.hub_id == hub_id, is_deleted)
        )
        if found is None:
            raise PageNotFound()

    async def _find(
        self, hub_id: UUID, page_id: UUID, attachment_id: UUID, *, every_version: bool, deleted: bool = False
    ) -> Attachment:
        """The attachment; without `every_version`, one with no current version is not found."""
        await self._require_page(hub_id, page_id, deleted=deleted)
        attachment = await self._session.scalar(
            select(Attachment)
            .where(
                Attachment.id == attachment_id,
                Attachment.page_id == page_id,
                *(() if every_version else (Attachment.current_version_id.is_not(None),)),
            )
            # The session may hold this attachment from before a new version; read it afresh.
            .execution_options(populate_existing=True)
        )
        if attachment is None:
            raise AttachmentNotFound()
        return attachment


def _been_current(every_version: bool) -> tuple:
    """The condition on attachment versions that limits them to those that have been current, unless `every_version`."""
    return () if every_version else (AttachmentVersion.has_been_current.is_(True),)


def _accepted(filename: str, data: bytes, limits: AttachmentLimits) -> AttachmentType:
    """The attachment type of a file named `filename` holding `data`; refuses what the wiki does not accept."""
    kind = attachment_type(filename)
    if kind is None:
        raise UnsupportedType()
    if len(data) > limits.largest_bytes:
        raise TooLarge(limits.largest_mb)
    if not _holds(kind, data):
        raise ContentMismatch()
    if kind.archive_folder is not None and _unpacked_size(data) > limits.largest_unpacked_bytes:
        raise TooLarge(limits.largest_unpacked_mb, when_unpacked=True)
    return kind


def _holds(kind: AttachmentType, data: bytes) -> bool:
    """Whether `data` is content of the attachment type `kind`."""
    if kind.is_text:
        return _is_text(data, may_open_with_markup=kind.may_open_with_markup)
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


def _is_text(data: bytes, *, may_open_with_markup: bool) -> bool:
    """Whether `data` is text as the text types hold it: UTF-8, no NUL byte and, unless it
    `may_open_with_markup` as Markdown may, not opening as markup.

    A leading byte-order mark is allowed. Nothing else is parsed: JSON or YAML
    that is not well-formed is still text.
    """
    if b"\x00" in data:
        return False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    if may_open_with_markup:
        return True
    start =text.lstrip(" \t\n\r\f")[:32].lower()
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


def _unpacked_size(archive_bytes: bytes) -> int:
    """What the members of a ZIP archive add up to, by the sizes its directory declares; nothing is unpacked."""
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        return sum(member.file_size for member in archive.infolist())


def _valid_name(raw: str | None) -> str:
    """The name an attachment is kept under: `raw` trimmed, if it is a valid file name.

    The name is shown to readers and sent in the Content-Disposition header.
    It is never part of a path in storage. A name that is not valid is
    refused (`FileNameNotValid`): one that, trimmed, is empty, has no
    extension, is longer than `LONGEST_NAME` characters, or holds a path separator or a
    control character.
    """
    name = (raw or "").strip()
    if (
        not extension_of(name)
        or len(name) > LONGEST_NAME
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
