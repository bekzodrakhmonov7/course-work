import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.audit import add_audit_log
from course_work.deps import get_current_user, get_db, get_hub_or_404, require_hub_role
from course_work.models import Attachment, HubRole, Page, User
from course_work.schemas import AttachmentPublic, SignedUrlResponse
from course_work.services.storage import get_storage_service

router = APIRouter(tags=["attachments"])

# Upload validation: allowed content types and size limits.
ALLOWED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "image/svg+xml",
}
ALLOWED_DOC_TYPES = {
    "text/plain",
    "text/markdown",
    "text/csv",
    "text/html",
    "application/json",
    "application/x-yaml",
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/rtf",
}
ALLOWED_CONTENT_TYPES = ALLOWED_IMAGE_TYPES | ALLOWED_DOC_TYPES
MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_DOC_SIZE = 50 * 1024 * 1024  # 50 MB


def _is_image_content_type(content_type: str) -> bool:
    return content_type.lower().startswith("image/")


async def _get_page_or_404(session: AsyncSession, hub_id: UUID, page_id: UUID) -> Page:
    page = await session.scalar(
        select(Page).where(Page.id == page_id, Page.hub_id == hub_id)
    )
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Page not found"
        )
    return page


@router.post(
    "/hubs/{hub_id}/pages/{page_id}/attachments",
    response_model=AttachmentPublic,
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    hub_id: UUID,
    page_id: UUID,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Attachment:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session, hub_id, current_user, {HubRole.admin, HubRole.editor}
    )
    await _get_page_or_404(session, hub_id, page_id)

    # 1. Read file content
    content = await file.read()
    file_size = len(content)
    filename = file.filename or "unnamed_file"
    # Normalize content type: strip any "; charset=..." suffix and lowercase.
    raw_content_type = (file.content_type or "").split(";")[0].strip().lower()
    content_type = raw_content_type or "application/octet-stream"

    # 2. Validate content type and size
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type: {content_type}. Allowed types: images (png, jpeg, gif, webp, svg) and common document formats (pdf, docx, xlsx, pptx, txt, md, csv, json, yaml, rtf, html).",
        )
    max_size = MAX_IMAGE_SIZE if _is_image_content_type(content_type) else MAX_DOC_SIZE
    if file_size > max_size:
        limit_mb = max_size // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File too large ({file_size} bytes). Maximum size for this file type is {limit_mb} MB.",
        )

    # 3. Generate attachment ID and storage path
    attachment_id = uuid.uuid4()
    storage_path = f"{hub_id}/{page_id}/{attachment_id}/{filename}"

    # 4. Upload file to storage backend
    storage_service = get_storage_service()
    await storage_service.upload_file(storage_path, content, content_type)

    # 5. Save metadata to database
    attachment = Attachment(
        id=attachment_id,
        page_id=page_id,
        filename=filename,
        content_type=content_type,
        file_size=file_size,
        storage_path=storage_path,
        created_by_id=current_user.id,
    )
    session.add(attachment)

    add_audit_log(
        session,
        action="page.attachment_uploaded",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        page_id=page_id,
        metadata={
            "attachment_id": str(attachment_id),
            "filename": filename,
            "file_size": file_size,
        },
    )
    await session.commit()
    await session.refresh(attachment)
    return attachment


@router.get(
    "/hubs/{hub_id}/pages/{page_id}/attachments",
    response_model=list[AttachmentPublic],
)
async def list_attachments(
    hub_id: UUID,
    page_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Attachment]:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session,
        hub_id,
        current_user,
        {HubRole.admin, HubRole.editor, HubRole.viewer},
    )
    await _get_page_or_404(session, hub_id, page_id)

    result = await session.scalars(
        select(Attachment)
        .where(Attachment.page_id == page_id)
        .order_by(Attachment.created_at.desc())
    )
    return list(result)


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
    current_user: User = Depends(get_current_user),
) -> dict:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session,
        hub_id,
        current_user,
        {HubRole.admin, HubRole.editor, HubRole.viewer},
    )
    await _get_page_or_404(session, hub_id, page_id)

    attachment = await session.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id, Attachment.page_id == page_id
        )
    )
    if attachment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found"
        )

    storage_service = get_storage_service()
    url = await storage_service.generate_signed_url(
        attachment.storage_path, attachment.id, expires_in=expires_in
    )
    return {"url": url, "expires_in": expires_in}


@router.delete(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_attachment(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session, hub_id, current_user, {HubRole.admin, HubRole.editor}
    )
    await _get_page_or_404(session, hub_id, page_id)

    attachment = await session.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id, Attachment.page_id == page_id
        )
    )
    if attachment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found"
        )

    # 1. Delete from storage backend
    storage_service = get_storage_service()
    await storage_service.delete_file(attachment.storage_path)

    # 2. Delete from database
    await session.delete(attachment)

    add_audit_log(
        session,
        action="page.attachment_deleted",
        actor_user_id=current_user.id,
        hub_id=hub_id,
        page_id=page_id,
        metadata={
            "attachment_id": str(attachment_id),
            "filename": attachment.filename,
        },
    )
    await session.commit()


@router.get("/attachments/signed-download")
async def signed_download(
    token: str,
    session: AsyncSession = Depends(get_db),
) -> FileResponse:
    storage_service = get_storage_service()
    try:
        attachment_id = storage_service.verify_signed_download_token(token)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)
        ) from e

    attachment = await session.get(Attachment, attachment_id)
    if attachment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found"
        )

    if storage_service.backend == "supabase":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Signed download only supported on local storage backend. Use generated Supabase signed URL.",
        )

    # Serve file from local storage
    file_path = storage_service.local_dir / attachment.storage_path
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Physical file not found on storage server",
        )

    return FileResponse(
        path=file_path,
        filename=attachment.filename,
        media_type=attachment.content_type,
    )
