"""HTTP routes for attachments: who may do what, and how bytes travel over HTTP.

The rules about attachments live in `course_work.services.attachments`, and
its refusals (`AttachmentError`) are turned into responses by the handler in
`create_app`. All but one are raised there: a request declaring a body no
attachment could need is refused here with the module's `TooLarge`, before the
body is read (`_SizeGuardedRoute`).
"""

import re
import time
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRoute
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
from course_work.services.attachments import (
    LARGEST_ATTACHMENT_BYTES,
    MB,
    Attachments,
    SignedLink,
    TooLarge,
)

# The 1 MB is what a multipart request may weigh beyond its file: boundaries and part headers.
_LARGEST_REQUEST = LARGEST_ATTACHMENT_BYTES + 1 * MB


class _SizeGuardedRoute(APIRoute):
    """A route that refuses a request declaring a body no attachment could need.

    FastAPI parses a multipart body, spooling the file to a temporary file on
    disk, before it resolves any dependency, the sign-in check included
    (`fastapi.routing.get_request_handler`). A dependency would come too late,
    so the guard wraps the route handler itself.
    """

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            declared = request.headers.get("content-length", "")
            if declared.isdecimal() and int(declared) > _LARGEST_REQUEST:
                raise TooLarge(
                    f"Request too large ({int(declared)} bytes). "
                    f"The largest attachment is {LARGEST_ATTACHMENT_BYTES // MB} MB."
                )
            return await handle(request)

        return guarded


router = APIRouter(tags=["attachments"])
# The upload is the only route with a body, so the only one that is guarded.
_upload_router = APIRouter(route_class=_SizeGuardedRoute)


async def _require_role(
    session: AsyncSession, hub_id: UUID, user: User, roles: set[HubRole]
) -> None:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, user, roles)


def encode_content_disposition(filename: str) -> str:
    """RFC 6266 compliant Content-Disposition with percent-encoded filename*.

    The plain `filename` is for old clients and is printable ASCII only, with
    no double quote and no backslash: a header cannot carry anything else.
    `filename*` carries the real name.
    """
    safe_fallback = re.sub(r'[^\x20-\x7e]|["\\]', "_", filename)
    return f"attachment; filename=\"fallback_{safe_fallback}\"; filename*=UTF-8''{quote(filename)}"


@_upload_router.post(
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
    # One byte past the largest limit is enough for `Attachments` to refuse the
    # file as too large, whatever length the request declared, or none.
    data = await file.read(LARGEST_ATTACHMENT_BYTES + 1)
    return await attachments.add(
        hub_id, page_id, current_user, file.filename, file.content_type, data
    )


router.include_router(_upload_router)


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
    link = await attachments.signed_link(hub_id, page_id, attachment_id, expires_in)
    path = router.url_path_for("read_signed_attachment", attachment_id=link.attachment_id)
    return {
        "url": f"{path}?expires={link.expires_at}&signature={link.signature}",
        "expires_in": expires_in,
    }


@router.get("/attachments/{attachment_id}/signed", name="read_signed_attachment")
async def read_signed_attachment(
    attachment_id: UUID,
    expires: int,
    signature: str,
    attachments: Attachments = Depends(get_attachments),
) -> Response:
    """The bytes of an image, for whoever holds a signed link to it.

    No session is asked for: the browser fetches an `<img>` without the session
    token, so the link itself is the leave. That is also why only images are
    served here (see docs/adr/0003).
    """
    download = await attachments.read_signed(SignedLink(attachment_id, expires, signature))
    return Response(
        content=download.data,
        media_type=download.content_type,
        # The browser may keep the image for as long as the link would still fetch it.
        headers={"Cache-Control": f"private, max-age={max(0, expires - int(time.time()))}"},
    )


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
