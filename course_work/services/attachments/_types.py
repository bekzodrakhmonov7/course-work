"""The attachment types the wiki accepts: the one table that says what may be an attachment.

An attachment type is told by the extension of the file name alone; the
Content-Type an upload declares plays no part. The content type stored with an
attachment is the one this table gives.
"""

from __future__ import annotations

from dataclasses import dataclass

from course_work.config import Settings

MB = 1024 * 1024


@dataclass(frozen=True)
class AttachmentLimits:
    """The sizes no attachment may exceed, whatever its type: settings of the installation's configuration."""

    largest_mb: int
    """The largest attachment."""
    largest_unpacked_mb: int
    """The largest a Word, Excel or PowerPoint file may unpack to, by the sizes its archive declares."""

    @classmethod
    def from_settings(cls, settings: Settings) -> AttachmentLimits:
        """The limits the installation's configuration sets."""
        return cls(settings.largest_attachment_mb, settings.largest_unpacked_attachment_mb)

    @property
    def largest_bytes(self) -> int:
        return self.largest_mb * MB

    @property
    def largest_unpacked_bytes(self) -> int:
        return self.largest_unpacked_mb * MB


@dataclass(frozen=True)
class AttachmentType:
    """One kind of content an attachment may hold."""

    content_type: str
    extensions: tuple[str, ...]
    """The extensions of the file names it is told by, lower case: ("jpg", "jpeg")."""
    searchable: bool = False
    """Whether its text becomes passages of the search index; the others are only kept, downloaded or shown."""
    is_image: bool = False
    is_text: bool = False
    """Whether it is text, checked as UTF-8; the others are checked against a signature."""
    may_open_with_markup: bool = False
    """For text: whether it may open as HTML does, as Markdown may. The other text types are refused when they do."""
    archive_folder: str | None = None
    """For Word, Excel and PowerPoint, which share the ZIP signature: the folder
    of the archive that tells them apart ("word/")."""


def _image(content_type: str, *extensions: str) -> AttachmentType:
    return AttachmentType(content_type, extensions, is_image=True)


def _document(content_type: str, *extensions: str, searchable: bool) -> AttachmentType:
    return AttachmentType(content_type, extensions, searchable=searchable)


def _office(content_type: str, extension: str, archive_folder: str) -> AttachmentType:
    return AttachmentType(content_type, (extension,), searchable=True, archive_folder=archive_folder)


def _text(content_type: str, *extensions: str, may_open_with_markup: bool = False) -> AttachmentType:
    return AttachmentType(
        content_type, extensions, searchable=True, is_text=True, may_open_with_markup=may_open_with_markup
    )


# SVG, HTML and XML are left out on purpose: a browser runs what they carry.
# Images, legacy Word and RTF are not searchable: the wiki reads no text from them.
ATTACHMENT_TYPES: tuple[AttachmentType, ...] = (
    _document("application/pdf", "pdf", searchable=True),
    _office("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx", "word/"),
    _document("application/msword", "doc", searchable=False),
    _office("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx", "xl/"),
    _office("application/vnd.openxmlformats-officedocument.presentationml.presentation", "pptx", "ppt/"),
    _document("application/rtf", "rtf", searchable=False),
    # Markdown may hold HTML, and a README often opens with it.
    _text("text/markdown", "md", may_open_with_markup=True),
    _text("text/plain", "txt"),
    _text("text/csv", "csv"),
    _text("application/json", "json"),
    _text("application/x-yaml", "yaml", "yml"),
    _image("image/png", "png"),
    _image("image/jpeg", "jpg", "jpeg"),
    _image("image/gif", "gif"),
    _image("image/webp", "webp"),
)

ACCEPTED_EXTENSIONS: tuple[str, ...] = tuple(
    extension for kind in ATTACHMENT_TYPES for extension in kind.extensions
)

_BY_EXTENSION = {extension: kind for kind in ATTACHMENT_TYPES for extension in kind.extensions}
_BY_CONTENT_TYPE = {kind.content_type: kind for kind in ATTACHMENT_TYPES}


def extension_of(filename: str) -> str:
    """What follows the last dot of the name, lower case; "" when there is no extension."""
    stem, dot, extension = filename.rpartition(".")
    return extension.lower() if dot and stem else ""


def attachment_type(filename: str) -> AttachmentType | None:
    """The attachment type the name's extension tells, or None if the wiki does not accept it."""
    return _BY_EXTENSION.get(extension_of(filename))


def is_image(content_type: str | None) -> bool:
    """Whether an attachment stored with this content type is shown as an image."""
    kind = _stored_as(content_type)
    return kind is not None and kind.is_image


def is_searchable(content_type: str | None) -> bool:
    """Whether the search index takes passages from an attachment stored with this content type."""
    kind = _stored_as(content_type)
    return kind is not None and kind.searchable


def _stored_as(content_type: str | None) -> AttachmentType | None:
    """The attachment type an attachment stored with this content type is of; None for one the table lacks."""
    return _BY_CONTENT_TYPE.get((content_type or "").lower())
