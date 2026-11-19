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
    MB,
    AttachmentLimits,
    AttachmentType,
    attachment_type,
    is_image,
    is_searchable,
)

__all__ = [
    "ATTACHMENT_TYPES",
    "AttachmentError",
    "AttachmentLimits",
    "AttachmentNotFound",
    "AttachmentType",
    "Attachments",
    "AttachmentVersionNotFound",
    "ContentMismatch",
    "DoomedBytes",
    "Download",
    "FileNameNotValid",
    "ListedVersion",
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
