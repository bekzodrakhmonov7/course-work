"""Indexer: chunk embedding + storage in PageChunk (pgvector)."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.database import AsyncSessionLocal
from course_work.models import Attachment, MAX_EMBEDDING_DIM, Page, PageChunk
from course_work.services.ai.factory import get_current_embedding_dimension, get_system_embedding
from course_work.services.storage import get_storage_service

from .extractor import extract_and_chunk_bytes, extract_and_chunk_html

logger = logging.getLogger(__name__)


def _pad_vector(vec: list[float]) -> list[float]:
    """Pad a vector to MAX_EMBEDDING_DIM with zeros.

    Handles numpy arrays (via .tolist()) and string representations
    (via json.loads) so any embedding provider works.
    """
    import json

    if vec is None:
        return [0.0] * MAX_EMBEDDING_DIM

    # Convert numpy array → list
    if hasattr(vec, "tolist"):
        vec = vec.tolist()

    # Parse a JSON / pgvector string → list
    if isinstance(vec, str):
        try:
            vec = json.loads(vec)
        except json.JSONDecodeError:
            # pgvector text format: [v1,v2,...]
            vec = [float(v.strip()) for v in vec.strip("[]").split(",") if v.strip()]

    if not isinstance(vec, list):
        raise TypeError(f"Expected list-like vector, got {type(vec).__name__}")

    if len(vec) >= MAX_EMBEDDING_DIM:
        return vec[:MAX_EMBEDDING_DIM]
    return vec + [0.0] * (MAX_EMBEDDING_DIM - len(vec))


async def _get_embedding_model(session: AsyncSession):
    """Get the configured embedding model (raises if none configured)."""
    embedding = await get_system_embedding(session)
    if embedding is None:
        raise RuntimeError("No embedding model configured. Set admin AI settings.")
    return embedding


async def _embed_chunks(session: AsyncSession, texts: list[str]) -> tuple[list[list[float]], int]:
    """Embed a list of text chunks using the system embedding model. Returns (padded_vectors, dimension).

    Handles rate-limit errors gracefully: if the provider returns 429, log a clear
    message and return empty vectors so the caller can decide whether to abort.
    """
    embedding = await _get_embedding_model(session)
    try:
        vectors = await embedding.aembed_documents(texts)
    except Exception as exc:
        # Detect rate-limit / quota-exceeded errors from common providers
        err_str = str(exc).lower()
        if any(k in err_str for k in ("rate limit", "quota", "resource_exhausted", "429")):
            logger.warning(
                "Embedding rate limit hit (%s). Skipping indexing for %d chunks. "
                "Chunks will not be searchable until rate limit resets.",
                type(exc).__name__,
                len(texts),
            )
            return [], 0
        raise
    dim = len(vectors[0]) if vectors else 0
    padded = [_pad_vector(v) for v in vectors]
    return padded, dim


async def _delete_page_content_chunks(session: AsyncSession, page_id: UUID) -> None:
    await session.execute(
        delete(PageChunk).where(
            PageChunk.page_id == page_id,
            PageChunk.source_type == "page",
        )
    )


async def _delete_attachment_chunks(session: AsyncSession, attachment_id: UUID) -> None:
    await session.execute(
        delete(PageChunk).where(PageChunk.attachment_id == attachment_id)
    )


async def index_page_content(session: AsyncSession, page: Page) -> int:
    """Extract, chunk, embed, and store page content chunks. Returns chunk count."""
    chunks = extract_and_chunk_html(page.content, title=page.title)
    if not chunks:
        await _delete_page_content_chunks(session, page.id)
        await session.commit()
        return 0

    vectors, dim = await _embed_chunks(session, chunks)

    await _delete_page_content_chunks(session, page.id)

    for idx, (text, vec) in enumerate(zip(chunks, vectors)):
        session.add(
            PageChunk(
                page_id=page.id,
                hub_id=page.hub_id,
                chunk_index=idx,
                content=text,
                source_type="page",
                embedding=vec,
                dimension=dim,
            )
        )

    await session.commit()
    return len(chunks)


async def index_attachment(session: AsyncSession, page: Page, attachment: Attachment) -> int:
    """Download attachment, extract, chunk, embed, and store. Returns chunk count."""
    storage = get_storage_service()

    try:
        content = await storage.download_file(attachment.storage_path)
    except RuntimeError as exc:
        logger.warning("Failed to download attachment %s: %s", attachment.id, exc)
        return 0
    chunks = extract_and_chunk_bytes(content, attachment.content_type, attachment.filename)
    if not chunks:
        await _delete_attachment_chunks(session, attachment.id)
        await session.commit()
        return 0

    vectors, dim = await _embed_chunks(session, chunks)

    await _delete_attachment_chunks(session, attachment.id)

    for idx, (text, vec) in enumerate(zip(chunks, vectors)):
        session.add(
            PageChunk(
                page_id=page.id,
                hub_id=page.hub_id,
                chunk_index=idx,
                content=text,
                source_type="attachment",
                attachment_id=attachment.id,
                embedding=vec,
                dimension=dim,
            )
        )

    await session.commit()
    return len(chunks)


async def reindex_page(session: AsyncSession, page_id: UUID) -> int:
    """Re-index page content + all attachments. Returns total chunk count."""
    page = await session.get(Page, page_id)
    if page is None:
        logger.warning("Page not found for reindex: %s", page_id)
        return 0

    # Re-index page content
    total = await index_page_content(session, page)

    # Re-index all attachments
    attachments = await session.scalars(
        select(Attachment).where(Attachment.page_id == page_id)
    )
    for attachment in attachments:
        total += await index_attachment(session, page, attachment)

    return total


async def delete_page_chunks(session: AsyncSession, page_id: UUID) -> None:
    """Remove all chunks for a page (used on page delete)."""
    await session.execute(delete(PageChunk).where(PageChunk.page_id == page_id))
    await session.commit()


async def delete_attachment_chunks(session: AsyncSession, attachment_id: UUID) -> None:
    """Remove all chunks for an attachment."""
    await _delete_attachment_chunks(session, attachment_id)
    await session.commit()


# --- BackgroundTasks entry points (own DB session) ---


async def bg_reindex_page(page_id: UUID) -> None:
    """BackgroundTasks entry point for page reindex."""
    async with AsyncSessionLocal() as session:
        try:
            await reindex_page(session, page_id)
        except Exception:
            logger.exception("Background reindex failed for page %s", page_id)


async def bg_index_attachment(page_id: UUID, attachment_id: UUID) -> None:
    """BackgroundTasks entry point for attachment indexing."""
    async with AsyncSessionLocal() as session:
        try:
            page = await session.get(Page, page_id)
            attachment = await session.get(Attachment, attachment_id)
            if page and attachment:
                await index_attachment(session, page, attachment)
        except Exception:
            logger.exception("Background index failed for attachment %s", attachment_id)


async def bg_delete_page_chunks(page_id: UUID) -> None:
    """BackgroundTasks entry point for page chunk deletion."""
    async with AsyncSessionLocal() as session:
        try:
            await delete_page_chunks(session, page_id)
        except Exception:
            logger.exception("Background delete failed for page %s", page_id)


async def bg_delete_attachment_chunks(attachment_id: UUID) -> None:
    """BackgroundTasks entry point for attachment chunk deletion."""
    async with AsyncSessionLocal() as session:
        try:
            await delete_attachment_chunks(session, attachment_id)
        except Exception:
            logger.exception("Background delete failed for attachment %s", attachment_id)
