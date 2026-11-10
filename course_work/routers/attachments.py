"""HTTP routes for attachments: who may do what, and how bytes travel over HTTP.

The rules about attachments live in `course_work.services.attachments`; a
refusal raised there (`AttachmentError`) is turned into a response by the
handler in `create_app`.
"""

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import (
    HUB_READ_ROLES,
    HUB_WRITE_ROLES,
    get_attachments,
    get_current_user,
    get_db,
    get_hub_or_404,
    require_hub_role,
)
from course_work.models import Attachment, HubRole, User
from course_work.rate_limit import limiter
from course_work.schemas import AttachmentPublic, SignedUrlResponse
from course_work.services.attachments import Attachments

router = APIRouter(tags=["attachments"])


async def _require_role(
    session: AsyncSession, hub_id: UUID, user: User, roles: set[HubRole]
) -> None:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, user, roles)


def encode_content_disposition(filename: str) -> str:
    """RFC 6266 compliant Content-Disposition with percent-encoded filename*."""
    safe_fallback = filename.replace('"', "_")
    return f"attachment; filename=\"fallback_{safe_fallback}\"; filename*=UTF-8''{quote(filename)}"


@router.post(
    "/hubs/{hub_id}/pages/{page_id}/attachments",
    response_model=AttachmentPublic,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("30/minute")
async def upload_attachment(
    request: Request,
    hub_id: UUID,
    page_id: UUID,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    current_user: User = Depends(get_current_user),
) -> Attachment:
    await _require_role(session, hub_id, current_user, HUB_WRITE_ROLES)
    return await attachments.add(
        hub_id, page_id, current_user, file.filename, file.content_type, await file.read()
    )


@router.get(
    "/hubs/{hub_id}/pages/{page_id}/attachments",
    response_model=list[AttachmentPublic],
)
async def list_attachments(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    current_user: User = Depends(get_current_user),
) -> list[Attachment]:
    await _require_role(session, hub_id, current_user, HUB_READ_ROLES)
    return await attachments.of_page(hub_id, page_id)


@router.get(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/signed-url",
    response_model=SignedUrlResponse,
)
async def get_attachment_signed_url(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    expires_in: int = 900,
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    current_user: User = Depends(get_current_user),
) -> dict:
    await _require_role(session, hub_id, current_user, HUB_READ_ROLES)
    url = await attachments.signed_link(hub_id, page_id, attachment_id, expires_in)
    return {"url": url, "expires_in": expires_in}


@router.get(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/download",
)
async def download_attachment_proxy(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    current_user: User = Depends(get_current_user),
):
    await _require_role(session, hub_id, current_user, HUB_READ_ROLES)
    download = await attachments.read(hub_id, page_id, attachment_id)
    return StreamingResponse(
        iter([download.data]),
        media_type=download.content_type,
        headers={"Content-Disposition": encode_content_disposition(download.filename)},
    )


@router.delete(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_attachment(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    current_user: User = Depends(get_current_user),
) -> None:
    await _require_role(session, hub_id, current_user, HUB_WRITE_ROLES)
    await attachments.delete(hub_id, page_id, attachment_id)
