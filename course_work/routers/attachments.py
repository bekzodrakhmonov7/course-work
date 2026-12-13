"""HTTP routes for attachments: who may do what, and how bytes travel over HTTP.

The rules about attachments live in `course_work.services.attachments`, and
its refusals (`AttachmentError`) are turned into responses by the handler in
`create_app`. All but one are raised there: a request declaring a body no
attachment could need is refused here with the module's `TooLarge`, before the
body is read (`_SizeGuardedRoute`).

Bytes handed over as a download are a security event (SR-14); an image shown in a
page is not one.
"""

import hashlib
import re
from collections.abc import Callable
from datetime import datetime
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession

from course_work import security_events
from course_work.deps import get_attachments, get_current_user, get_db, get_hub_access, get_now
from course_work.hub_access import HubAccess
from course_work.models import Attachment, User
from course_work.rate_limit import limiter
from course_work.schemas import AttachmentPublic, AttachmentVersionPublic, IndexStatusPublic
from course_work.security_events import EventType, ObjectType
from course_work.services.attachments import (
    MB,
    Attachments,
    Download,
    ListedVersion,
    PageNotFound,
    TooLarge,
    attachment_limits,
    is_image,
)
from course_work.services.indexing import (
    TryAgainRefused,
    VersionIndexStatus,
    index_statuses_of_attachments,
    newest,
    try_again,
)

# What a multipart request may weigh beyond its file: boundaries and part headers.
_FORM_MARGIN = 1 * MB


class _SizeGuardedRoute(APIRoute):
    """A route that refuses a request declaring a body no attachment could need,
    by the largest attachment in force.

    FastAPI parses a multipart body, spooling the file to a temporary file on
    disk, before it resolves any dependency, the sign-in check included
    (`fastapi.routing.get_request_handler`). A dependency would come too late,
    so the guard wraps the route handler itself.
    """

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            declared = request.headers.get("content-length", "")
            if declared.isdecimal():
                async with request.app.state.sessions() as session:
                    limits = await attachment_limits(session)
                if int(declared) > limits.largest_bytes + _FORM_MARGIN:
                    raise TooLarge(limits.largest_mb)
            return await handle(request)

        return guarded


router = APIRouter(tags=["attachments"])
# The upload is the only route with a body, so the only one that is guarded.
_upload_router = APIRouter(route_class=_SizeGuardedRoute)


async def _for_editors(session: AsyncSession, attachments: list[Attachment]) -> list[AttachmentPublic]:
    """The attachments as editors and hub administrators are served them: with the index status of their newest
    version."""
    statuses = await index_statuses_of_attachments(session, [attachment.id for attachment in attachments])
    return [
        AttachmentPublic.model_validate(attachment).model_copy(
            update={"index_status": IndexStatusPublic.model_validate(newest(statuses[attachment.id]))}
        )
        for attachment in attachments
    ]


def encode_content_disposition(filename: str, disposition: str = "attachment") -> str:
    """RFC 6266 compliant Content-Disposition with percent-encoded filename*.

    The plain `filename` is for old clients and is printable ASCII only, with
    no double quote and no backslash: a header cannot carry anything else.
    `filename*` carries the real name.
    """
    safe_fallback = re.sub(r'[^\x20-\x7e]|["\\]', "_", filename)
    return f"{disposition}; filename=\"fallback_{safe_fallback}\"; filename*=UTF-8''{quote(filename)}"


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
    hub_access: HubAccess = Depends(get_hub_access),
    current_user: User = Depends(get_current_user),
) -> AttachmentPublic:
    await hub_access.change(hub_id)
    # One byte past the limit is enough for `Attachments` to refuse the file as
    # too large, whatever length the request declared, or none.
    data = await file.read((await attachment_limits(session)).largest_bytes + 1)
    # The Content-Type the upload declares is not passed on: the file name tells what the file is.
    [added] = await _for_editors(session, [await attachments.add(hub_id, page_id, current_user, file.filename, data)])
    return added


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
    hub_access: HubAccess = Depends(get_hub_access),
) -> list[Attachment] | list[AttachmentPublic]:
    if not (await hub_access.read(hub_id)).every_version:
        return await attachments.of_page(hub_id, page_id, every_version=False)
    return await _for_editors(session, await attachments.of_page(hub_id, page_id, every_version=True))


@router.get(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/versions",
    response_model=list[AttachmentVersionPublic],
)
async def list_attachment_versions(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    hub_access: HubAccess = Depends(get_hub_access),
) -> list[ListedVersion] | list[AttachmentVersionPublic]:
    """The attachment's versions, newest first, for every member who reads the page: editors and hub
    administrators list every version with its index status, viewers those that have been current (docs/adr/0005).
    """
    if not (await hub_access.read(hub_id)).every_version:
        return await attachments.versions(hub_id, page_id, attachment_id, every_version=False)
    versions = await attachments.versions(hub_id, page_id, attachment_id, every_version=True)
    statuses = (await index_statuses_of_attachments(session, [attachment_id]))[attachment_id]
    return [
        AttachmentVersionPublic.model_validate(version).model_copy(
            update={"index_status": IndexStatusPublic.model_validate(statuses[version.version_number])}
        )
        for version in versions
    ]


@router.post(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/versions/{version_id}/try-again",
    response_model=IndexStatusPublic,
)
async def try_attachment_version_again(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    version_id: UUID,
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    hub_access: HubAccess = Depends(get_hub_access),
    now: Callable[[], datetime] = Depends(get_now),
) -> VersionIndexStatus:
    """Index a failed version again, while it is the newest of its attachment; 409 for any other version."""
    await hub_access.change(hub_id)
    version = await attachments.version(hub_id, page_id, attachment_id, version_id)
    try:
        return await try_again(session, version, now=now())
    except TryAgainRefused as refused:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(refused)) from refused


# What every response carrying an attachment's bytes says, whatever the global
# middleware adds: opened directly in a tab, the bytes run no script and load nothing.
_BYTES_HEADERS = {
    "Content-Security-Policy": "sandbox; default-src 'none'",
    "X-Content-Type-Options": "nosniff",
}


def _is_among(etag: str, if_none_match: str | None) -> bool:
    """Whether the `If-None-Match` header names this entity tag (weak comparison, RFC 9110)."""
    if not if_none_match:
        return False
    named = {tag.strip().removeprefix("W/") for tag in if_none_match.split(",")}
    return "*" in named or etag in named


@router.get(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/download",
)
async def download_attachment(
    request: Request,
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    hub_access: HubAccess = Depends(get_hub_access),
    current_user: User = Depends(get_current_user),
) -> Response:
    """The attachment's bytes: the one route they leave the wiki by (docs/adr/0004).

    The session and the caller's membership of the hub are checked on every
    request. An image comes back inline, so a page can show it, and may be kept
    by the browser, which must still ask here before each display: a member
    whose copy is good is answered "not modified", anyone else is refused.
    Everything else comes back as a download, is never kept and is a security
    event; showing an image is not one, or the events would tell who read which
    page. Of a deleted page, an image is served to whoever may read that page,
    and nothing else to anyone.

    The bytes are those of the current version, for everyone; while there is none, a viewer finds no
    attachment and an editor or a hub administrator is served the newest version.
    """
    access = await hub_access.read(hub_id)
    try:
        download = await attachments.read(hub_id, page_id, attachment_id, every_version=access.every_version)
    except PageNotFound:
        # An image of a deleted page is for whoever may read that page; a document of one is for nobody.
        await hub_access.read_deleted(hub_id, page_id)
        download = await attachments.read_image_of_deleted_page(hub_id, page_id, attachment_id)
    if not is_image(download.content_type):
        return await _as_a_download(session, download, current_user, hub_id, page_id, attachment_id)
    etag = f'"{hashlib.sha256(download.data).hexdigest()}"'
    headers = {
        **_BYTES_HEADERS,
        "Content-Disposition": encode_content_disposition(download.filename, "inline"),
        "Cache-Control": "private, no-cache",
        "ETag": etag,
    }
    if _is_among(etag, request.headers.get("if-none-match")):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(content=download.data, media_type=download.content_type, headers=headers)


@router.get(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/versions/{version_number}/download",
)
async def download_attachment_version(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    version_number: int,
    session: AsyncSession = Depends(get_db),
    attachments: Attachments = Depends(get_attachments),
    hub_access: HubAccess = Depends(get_hub_access),
    current_user: User = Depends(get_current_user),
) -> Response:
    """The bytes of one attachment version, checked as the attachment's own route checks them; a viewer
    is served only a version that has been current.

    Always a download, an image included, under a name that carries the version's number:
    an image is shown in a page through the attachment's own route only. So it is always a security event.
    """
    access = await hub_access.read(hub_id)
    download = await attachments.read_version(
        hub_id, page_id, attachment_id, version_number, every_version=access.every_version
    )
    return await _as_a_download(session, download, current_user, hub_id, page_id, attachment_id)


async def _as_a_download(
    session: AsyncSession, download: Download, by: User, hub_id: UUID, page_id: UUID, attachment_id: UUID
) -> Response:
    """The bytes as a download that is never kept (docs/adr/0004), recorded as an `attachment_downloaded` event of
    the version handed over."""
    await security_events.record(
        session,
        EventType.attachment_downloaded,
        actor=by,
        target=(ObjectType.attachment_version, download.version_id),
        hub=hub_id,
        details={"version_number": download.version_number, "page_id": page_id, "attachment_id": attachment_id},
    )
    await session.commit()
    return Response(
        content=download.data,
        media_type=download.content_type,
        headers={
            **_BYTES_HEADERS,
            "Content-Disposition": encode_content_disposition(download.filename),
            "Cache-Control": "private, no-store",
        },
    )


@router.delete(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_attachment(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    attachments: Attachments = Depends(get_attachments),
    hub_access: HubAccess = Depends(get_hub_access),
) -> None:
    await hub_access.change(hub_id)
    await attachments.delete(hub_id, page_id, attachment_id)
