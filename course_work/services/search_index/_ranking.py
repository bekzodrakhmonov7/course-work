"""Passages, and ranking them by nearness to a query vector.

The database ranks with pgvector: cosine distance, nearest first, over the
passages in the given hubs whose stored vector has the query vector's real length.
Of a page's text and of an attachment, only the passages of its current version are found (docs/adr/0005).
Passages of a deleted page stay in the index but are never found.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pgvector import Vector
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import MAX_EMBEDDING_DIM


@dataclass(frozen=True)
class Passage:
    """A stretch of text from a page or an attachment, as returned by a search."""

    id: UUID
    page_id: UUID
    hub_id: UUID
    attachment_id: UUID | None
    attachment_version_id: UUID | None  # the attachment version a passage of an attachment came from
    source_type: str  # "page" or "attachment"
    position: int  # 0-based order within its page text or attachment
    text: str
    distance: float  # cosine distance to the question; 0 is an exact match


async def nearest_passages(
    session: AsyncSession,
    hub_ids: list[UUID],
    query_vector: list[float],
    dimension: int,
    limit: int,
) -> list[Passage]:
    """The `limit` passages nearest to `query_vector` within `hub_ids`.

    `query_vector` is padded to the stored width; `dimension` is its real length.
    """
    rows = await _rank(session, hub_ids, query_vector, dimension, limit)
    return [
        Passage(
            id=row["id"],
            page_id=row["page_id"],
            hub_id=row["hub_id"],
            attachment_id=row["attachment_id"],
            attachment_version_id=row["attachment_version_id"],
            source_type=row["source_type"],
            position=row["chunk_index"],
            text=row["content"],
            distance=float(row["score"]),
        )
        for row in rows
    ]


async def _rank(
    session: AsyncSession, hub_ids: list[UUID], query_vector: list[float], dimension: int, limit: int
) -> list[dict[str, Any]]:
    hub_id_placeholders = ", ".join(f":hub_{i}" for i in range(len(hub_ids)))
    params: dict[str, Any] = {f"hub_{i}": str(hub_id) for i, hub_id in enumerate(hub_ids)}
    # The pgvector asyncpg codec is not registered, so the vector travels as
    # text. pgvector's own serializer turns numpy scalars, arrays and plain
    # lists alike into valid vector text ([v1,v2,...]).
    params["query_vec"] = Vector._to_db(query_vector, MAX_EMBEDDING_DIM)
    params["limit"] = limit
    params["dim"] = dimension

    sql = text(f"""
        SELECT
            id,
            page_id,
            hub_id,
            chunk_index,
            content,
            source_type,
            attachment_id,
            attachment_version_id,
            embedding <=> :query_vec AS score
        FROM page_chunks
        WHERE hub_id IN ({hub_id_placeholders})
          AND dimension = :dim
          AND page_id IN (SELECT id FROM pages WHERE deletion_id IS NULL)
          AND (
              page_version_id IN (SELECT current_version_id FROM pages)
              OR attachment_version_id IN (SELECT current_version_id FROM attachments)
          )
        ORDER BY embedding <=> :query_vec
        LIMIT :limit
    """)

    result = await session.execute(sql, params)
    return [dict(row) for row in result.mappings().all()]

