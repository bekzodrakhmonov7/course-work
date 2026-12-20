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
    MalwareFlagged,
    NotFound,
    NotScanned,
    PageNotFound,
    RefusedByTheMalwareScan,
    Storage,
    StorageFailed,
    TooLarge,
    UnsupportedType,
)
from ._limits import (
    LARGEST_MB_AT_LEAST,
    LARGEST_MB_AT_MOST,
    LARGEST_UNPACKED_MB_AT_LEAST,
    LARGEST_UNPACKED_MB_AT_MOST,
    attachment_limits,
    set_attachment_limits,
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
    "LARGEST_MB_AT_LEAST",
    "LARGEST_MB_AT_MOST",
    "LARGEST_UNPACKED_MB_AT_LEAST",
    "LARGEST_UNPACKED_MB_AT_MOST",
    "attachment_limits",
    "set_attachment_limits",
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
    "MalwareFlagged",
    "NotFound",
    "NotScanned",
    "PageNotFound",
    "RefusedByTheMalwareScan",
    "Storage",
    "StorageFailed",
    "TooLarge",
    "UnsupportedType",
    "attachment_type",
    "is_image",
    "is_searchable",
]
