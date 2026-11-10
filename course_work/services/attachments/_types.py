"""The attachment types the wiki accepts: the one table that says what may be an attachment."""

from __future__ import annotations

from dataclasses import dataclass

MB = 1024 * 1024


@dataclass(frozen=True)
class AttachmentType:
    """One kind of content an attachment may hold."""

    content_type: str
    name: str
    """What people call it, as shown in messages: "pdf"."""
    max_bytes: int
    is_image: bool = False
    has_signature: bool = True
    """Whether its bytes open with a signature the declared type can be checked against.
    Plain-text types have none."""


def _image(content_type: str, name: str) -> AttachmentType:
    return AttachmentType(content_type, name, max_bytes=10 * MB, is_image=True)


def _document(content_type: str, name: str) -> AttachmentType:
    return AttachmentType(content_type, name, max_bytes=50 * MB)


def _text(content_type: str, name: str) -> AttachmentType:
    return AttachmentType(content_type, name, max_bytes=50 * MB, has_signature=False)


# SVG and HTML are left out on purpose: both can carry scripts.
ATTACHMENT_TYPES: tuple[AttachmentType, ...] = (
    _image("image/png", "png"),
    _image("image/jpeg", "jpeg"),
    _image("image/gif", "gif"),
    _image("image/webp", "webp"),
    _document("application/pdf", "pdf"),
    _document("application/msword", "doc"),
    _document("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
    _document("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    _document("application/vnd.openxmlformats-officedocument.presentationml.presentation", "pptx"),
    _text("text/plain", "txt"),
    _text("text/markdown", "md"),
    _text("text/csv", "csv"),
    _text("application/json", "json"),
    _text("application/x-yaml", "yaml"),
    _document("application/rtf", "rtf"),
)

_BY_CONTENT_TYPE = {kind.content_type: kind for kind in ATTACHMENT_TYPES}


def normalized(content_type: str | None) -> str:
    """A Content-Type header value reduced to its bare, lower-case type; "" when there is none."""
    return (content_type or "").split(";")[0].strip().lower()


def attachment_type(content_type: str | None) -> AttachmentType | None:
    """The attachment type a content type names, or None if the wiki does not accept it."""
    return _BY_CONTENT_TYPE.get(normalized(content_type))


def is_image(content_type: str | None) -> bool:
    """Whether an attachment of this content type is shown as an image.

    Also answers for attachments stored before their type stopped being
    accepted (SVG was, for a few days): those keep being told by the "image/"
    prefix, as they were when they were added.
    """
    kind = attachment_type(content_type)
    if kind is not None:
        return kind.is_image
    return normalized(content_type).startswith("image/")


def accepted_types() -> str:
    """The accepted attachment types, worded for a message to the user."""
    images = ", ".join(kind.name for kind in ATTACHMENT_TYPES if kind.is_image)
    documents = ", ".join(kind.name for kind in ATTACHMENT_TYPES if not kind.is_image)
    return f"images ({images}) and common document formats ({documents})"
