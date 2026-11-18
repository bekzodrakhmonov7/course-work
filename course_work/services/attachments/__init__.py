"""Attachments: adding, reading and deleting the attachments of a page.

Everything outside this package uses the names exported here; the modules
whose names start with an underscore are its implementation.
"""

from ._lifecycle import (
    AttachmentError,
    AttachmentNotFound,
    Attachments,
    AttachmentVersionNotFound,
    ContentMismatch,
    DoomedBytes,
    Download,
    FileNameNotValid,
    ListedVersion,
    NotFound,
    PageNotFound,
    Storage,
    StorageFailed,
    TooLarge,
    UnsupportedType,
)
from ._types import (
    ATTACHMENT_TYPES,
    LARGEST_ATTACHMENT_BYTES,
    MB,
    AttachmentType,
    attachment_type,
    is_image,
    is_searchable,
)

__all__ = [
    "ATTACHMENT_TYPES",
    "AttachmentError",
    "AttachmentNotFound",
    "AttachmentType",
    "Attachments",
    "AttachmentVersionNotFound",
    "ContentMismatch",
    "DoomedBytes",
    "Download",
    "FileNameNotValid",
    "ListedVersion",
    "LARGEST_ATTACHMENT_BYTES",
    "MB",
    "NotFound",
    "PageNotFound",
    "Storage",
    "StorageFailed",
    "TooLarge",
    "UnsupportedType",
    "attachment_type",
    "is_image",
    "is_searchable",
]
