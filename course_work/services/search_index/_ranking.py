"""Passages and the two ways of ranking them by nearness to a query vector.

Postgres ranks inside the database with pgvector; every other database (SQLite
in local development and tests) loads the candidates and ranks them in Python.
Both give cosine distance, nearest first, over the same candidates: passages in
the given hubs whose stored vector has the query vector's real length.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pgvector import Vector
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import MAX_EMBEDDING_DIM, PageChunk

from ._vectors import cosine_distance


@dataclass(frozen=True)
class Passage:
    """A stretch of text from a page or an attachment, as returned by a search."""

    id: UUID
    page_id: UUID
    hub_id: UUID
    attachment_id: UUID | None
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
    if session.get_bind().dialect.name == "postgresql":
        rows = await _rank_in_postgres(session, hub_ids, query_vector, dimension, limit)
    else:
        rows = await _rank_in_python(session, hub_ids, query_vector, dimension, limit)
    return [
        Passage(
            id=row["id"],
            page_id=row["page_id"],
            hub_id=row["hub_id"],
            attachment_id=row["attachment_id"],
            # Raw SQL yields the enum's text; the ORM yields the enum member.
            source_type=getattr(row["source_type"], "value", row["source_type"]),
            position=row["chunk_index"],
            text=row["content"],
            distance=float(row["score"]),
        )
        for row in rows
    ]


async def _rank_in_postgres(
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
            embedding <=> :query_vec AS score
        FROM page_chunks
        WHERE hub_id IN ({hub_id_placeholders})
          AND dimension = :dim
        ORDER BY embedding <=> :query_vec
        LIMIT :limit
    """)

    result = await session.execute(sql, params)
    return [dict(row) for row in result.mappings().all()]


async def _rank_in_python(
    session: AsyncSession, hub_ids: list[UUID], query_vector: list[float], dimension: int, limit: int
) -> list[dict[str, Any]]:
    """Loads every candidate and scores it here, so it only suits small knowledge bases."""
    result = await session.scalars(
        select(PageChunk).where(PageChunk.hub_id.in_(hub_ids), PageChunk.dimension == dimension)
    )
    scored = [
        (cosine_distance(query_vector, chunk.embedding), chunk)
        for chunk in result
        if chunk.embedding
    ]
    scored.sort(key=lambda pair: pair[0])
    return [
        {
            "id": chunk.id,
            "page_id": chunk.page_id,
            "hub_id": chunk.hub_id,
            "chunk_index": chunk.chunk_index,
            "content": chunk.content,
            "source_type": chunk.source_type,
            "attachment_id": chunk.attachment_id,
            "score": score,
        }
        for score, chunk in scored[:limit]
    ]
