"""The sizes no attachment may exceed, whatever its type: a wiki-wide setting (GLOSSARY "Attachment type").

A limit is checked when an attachment is uploaded, so a change holds for uploads after it; an attachment already
uploaded stays as it is.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import AttachmentSizeLimits, User
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import WikiWideSetting

from ._types import AttachmentLimits

# The limits in force until a system administrator sets others, in MB.
LARGEST_MB = 25
LARGEST_UNPACKED_MB = 100
# The bounds of what a system administrator sets, in whole MB.
LARGEST_MB_AT_LEAST = 1
LARGEST_MB_AT_MOST = 1024
LARGEST_UNPACKED_MB_AT_LEAST = 1
LARGEST_UNPACKED_MB_AT_MOST = 4096

ATTACHMENT_LIMITS = WikiWideSetting(
    AttachmentSizeLimits,
    {"largest_attachment_mb": LARGEST_MB, "largest_unpacked_attachment_mb": LARGEST_UNPACKED_MB},
    EventType.attachment_limits_set,
)


async def attachment_limits(session: AsyncSession) -> AttachmentLimits:
    """The limits in force: what a system administrator set, or `LARGEST_MB` and `LARGEST_UNPACKED_MB` until one
    does."""
    limits = await ATTACHMENT_LIMITS.get(session)
    return AttachmentLimits(limits["largest_attachment_mb"], limits["largest_unpacked_attachment_mb"])


async def set_attachment_limits(session: AsyncSession, limits: AttachmentLimits, *, by: User) -> None:
    """Set the limits for uploads from now on. Commits.

    The caller has checked that `by` is a system administrator and that both are within their bounds.
    """
    await ATTACHMENT_LIMITS.set(
        session,
        {"largest_attachment_mb": limits.largest_mb, "largest_unpacked_attachment_mb": limits.largest_unpacked_mb},
        by=by,
    )
