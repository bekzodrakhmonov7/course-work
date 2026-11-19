"""Pages: creating, saving, moving, restoring and deleting the pages of a hub, and restoring deleted pages, for the period of restoring.

Everything outside this package uses the names exported here; the modules
whose names start with an underscore are its implementation.
"""

from ._lifecycle import (
    AlreadyLatest,
    CurrentPage,
    DeletedPage,
    DeletedTree,
    InvalidMove,
    NotFound,
    PageError,
    PageNotFound,
    Pages,
    ParentNotFound,
    VersionNotFound,
)
from ._period import RESTORABLE_DAYS_AT_LEAST, RESTORABLE_DAYS_AT_MOST, restorable_days, set_restorable_days

__all__ = [
    "RESTORABLE_DAYS_AT_LEAST",
    "RESTORABLE_DAYS_AT_MOST",
    "AlreadyLatest",
    "CurrentPage",
    "DeletedPage",
    "DeletedTree",
    "InvalidMove",
    "NotFound",
    "PageError",
    "PageNotFound",
    "Pages",
    "ParentNotFound",
    "VersionNotFound",
    "restorable_days",
    "set_restorable_days",
]
