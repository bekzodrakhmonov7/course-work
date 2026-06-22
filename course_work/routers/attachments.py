import logging
import re
import uuid
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

import filetype
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_current_user, get_db, get_hub_or_404, require_hub_role
from course_work.models import Attachment, HubRole, Page, User
from course_work.rate_limit import limiter
from course_work.schemas import AttachmentPublic, SignedUrlResponse
from course_work.services.rag.indexer import bg_delete_attachment_chunks, bg_index_attachment
from course_work.services.storage import get_storage_service

logger = logging.getLogger(__name__)
router = APIRouter(tags=["attachments"])

ALLOWED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
}
ALLOWED_DOC_TYPES = {
    "text/plain",
    "text/markdown",
    "text/csv",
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
MAX_IMAGE_SIZE = 10 * 1024 * 1024
MAX_DOC_SIZE = 50 * 1024 * 1024

TEXT_CONTENT_TYPES = {
    "text/plain", "text/markdown", "text/csv",
    "application/json", "application/x-yaml",
}

CONTENT_TYPE_EXTENSIONS = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
    "text/plain": ".txt", "text/markdown": ".md", "text/csv": ".csv",
    "application/json": ".json", "application/x-yaml": ".yaml",
    "application/pdf": ".pdf", "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/rtf": ".rtf",
}


def _is_image_content_type(content_type: str) -> bool:
    return content_type.lower().startswith("image/")


def sanitize_filename(raw_filename: str | None) -> str:
    """Strip path traversal, control characters, null bytes, and percent signs from filename.

    Returns a safe filename suitable for the Content-Disposition header and
    Supabase storage path. Falls back to "unnamed_file" if the result is empty.
    The percent sign is replaced with "_" because it is the URL-encoding escape
    character — a filename containing %2F would be decoded to / by Supabase,
    creating unexpected subdirectories (path manipulation).
    """
    if not raw_filename:
        return "unnamed_file"
    name = Path(raw_filename).name
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    name = name.replace("%", "_")
    if not name or name in (".", ".."):
        return "unnamed_file"
    return name[:255]


def encode_content_disposition(filename: str) -> str:
    """RFC 6266 compliant Content-Disposition with percent-encoded filename*."""
    safe_fallback = filename.replace('"', "_")
    return f"attachment; filename=\"fallback_{safe_fallback}\"; filename*=UTF-8''{quote(filename)}"


async def _get_page_or_404(session: AsyncSession, hub_id: UUID, page_id: UUID) -> Page:
    page = await session.scalar(
        select(Page).where(Page.id == page_id, Page.hub_id == hub_id)
    )
    if page is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Page not found"
        )
    return page


def _validate_content_type(content_bytes: bytes, declared_type: str) -> None:
    """Use magic-byte sniffing to verify the file content matches the declared type.

    Text-based types (txt, md, csv, json, yaml) cannot be verified by magic
    bytes and are skipped. Binary types (images, PDF, DOCX, etc.) are checked
    against the first 4096 bytes of content.
    """
    if declared_type in TEXT_CONTENT_TYPES:
        return
    kind = filetype.guess(content_bytes[:4096])
    if kind is None or kind.mime != declared_type:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"File content does not match declared type '{declared_type}'. "
                   f"The file may be corrupted, mislabeled, or the Content-Type header was spoofed.",
        )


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
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Attachment:
    """BPMN State Machine (SM2) — Document Upload Flow."""
    await get_hub_or_404(session, hub_id)
    await require_hub_role(
        session, hub_id, current_user, {HubRole.admin, HubRole.editor}
    )
    await _get_page_or_404(session, hub_id, page_id)

    # ── STATE: INITIATED ─────────────────────────────────────────
    # entry: log_upload_start   → log "upload request received"
    # exit:  normalize_filename  → strip path, set fallback name
    content = await file.read()
    file_size = len(content)
    filename = sanitize_filename(file.filename)
    raw_content_type = (file.content_type or "").split(";")[0].strip().lower()
    content_type = raw_content_type or "application/octet-stream"

    # ── DECISION: "Is the file format supported?" ────────────────
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type: {content_type}. Allowed types: images (png, jpeg, gif, webp) and common document formats (pdf, docx, xlsx, pptx, txt, md, csv, json, yaml, rtf).",
        )
    max_size = MAX_IMAGE_SIZE if _is_image_content_type(content_type) else MAX_DOC_SIZE
    if file_size > max_size:
        limit_mb = max_size // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File too large ({file_size} bytes). Maximum size for this file type is {limit_mb} MB.",
        )

    # ── STATE: RECEIVING ─────────────────────────────────────────
    # entry: read_file           → read UploadFile bytes (done above)
    # exit:  detect_content_type → parse Content-Type header
    # Verify the file content matches the declared Content-Type (magic-byte sniffing)
    _validate_content_type(content, content_type)

    # ── STATE: STORING ───────────────────────────────────────────
    # entry: upload_to_storage   → PUT original file to Supabase Storage
    # exit:  save_metadata       → insert Attachment row in DB
    attachment_id = uuid.uuid4()
    storage_path = f"{hub_id}/{page_id}/{attachment_id}/{filename}"

    storage_service = get_storage_service()
    await storage_service.upload_file(storage_path, content, content_type)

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
    await session.commit()
    await session.refresh(attachment)

    # ── STATE: INGESTING ─────────────────────────────────────────
    # entry: schedule_background_task → fire bg_index_attachment
    background_tasks.add_task(bg_index_attachment, page_id, attachment.id)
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
    if expires_in < 60 or expires_in > 3600:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="expires_in must be between 60 and 3600 seconds",
        )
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


@router.get(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}/download",
)
async def download_attachment_proxy(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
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
    try:
        file_bytes = await storage_service.download_file(attachment.storage_path)
    except RuntimeError:
        logger.exception("Storage download failed for attachment %s", attachment_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to retrieve file from storage",
        )

    safe_filename = sanitize_filename(attachment.filename)
    return StreamingResponse(
        iter([file_bytes]),
        media_type=attachment.content_type or "application/octet-stream",
        headers={"Content-Disposition": encode_content_disposition(safe_filename)},
    )


@router.delete(
    "/hubs/{hub_id}/pages/{page_id}/attachments/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_attachment(
    hub_id: UUID,
    page_id: UUID,
    attachment_id: UUID,
    background_tasks: BackgroundTasks,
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

    storage_service = get_storage_service()
    await storage_service.delete_file(attachment.storage_path)

    await session.delete(attachment)
    await session.commit()
    background_tasks.add_task(bg_delete_attachment_chunks, attachment_id)
