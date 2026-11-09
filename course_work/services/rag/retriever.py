"""Custom LangChain BaseRetriever over PageChunk (pgvector) with hub RBAC."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pgvector import Vector
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_accessible_hub_ids
from course_work.models import MAX_EMBEDDING_DIM, PageChunk, User
from course_work.services.ai.factory import get_embedding
from course_work.services.rag.vectors import cosine_distance, pad_vector

from pydantic import ConfigDict


class HubScopedRetriever(BaseRetriever):
    """Retrieve relevant chunks from PageChunk with hub-level RBAC."""

    session: AsyncSession
    user: User
    top_k: int = 5
    hub_scope: UUID | None = None

    model_config = ConfigDict(arbitrary_types_allowed=True)

    async def _aget_relevant_documents(
        self, query: str, *, run_manager: Any = None
    ) -> list[Document]:
        embedding_model = get_embedding()
        if embedding_model is None:
            return []

        query_vec_raw = await embedding_model.aembed_query(query)
        # The indexer stores each chunk's real vector length in `dimension`, so
        # match on the query vector's real length. The provider registry is not
        # a reliable source for it (a model may return more than it lists).
        dim = len(query_vec_raw)
        query_vec = pad_vector(query_vec_raw)

        # If a hub scope is set, verify the user has access and restrict to that hub.
        if self.hub_scope is not None:
            from course_work.deps import require_hub_access
            try:
                await require_hub_access(self.session, self.hub_scope, self.user)
                hub_ids = [self.hub_scope]
            except Exception:
                return []
        else:
            hub_ids = await get_accessible_hub_ids(self.session, self.user)
            if not hub_ids:
                return []

        if self.session.get_bind().dialect.name == "postgresql":
            rows = await self._search_pgvector(hub_ids, query_vec, dim)
        else:
            rows = await self._search_in_python(hub_ids, query_vec, dim)

        return [
            Document(
                page_content=row["content"],
                metadata={
                    "chunk_id": str(row["id"]),
                    "page_id": str(row["page_id"]),
                    "hub_id": str(row["hub_id"]),
                    "chunk_index": row["chunk_index"],
                    "source_type": _source_type_value(row["source_type"]),
                    "attachment_id": str(row["attachment_id"]) if row["attachment_id"] else None,
                    "score": float(row["score"]),
                },
            )
            for row in rows
        ]

    async def _search_pgvector(
        self, hub_ids: list[UUID], query_vec: list[float], dim: int
    ) -> list[dict[str, Any]]:
        """Nearest chunks by cosine distance, ranked inside Postgres."""
        hub_id_placeholders = ", ".join(f":hub_{i}" for i in range(len(hub_ids)))
        params: dict[str, Any] = {f"hub_{i}": str(hid) for i, hid in enumerate(hub_ids)}
        # Use pgvector's canonical text serializer so numpy scalars, arrays,
        # and plain lists all produce valid pgvector text (e.g. [v1,v2,...]).
        params["query_vec"] = Vector._to_db(query_vec, MAX_EMBEDDING_DIM)
        params["limit"] = self.top_k
        params["dim"] = dim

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

        result = await self.session.execute(sql, params)
        return [dict(row) for row in result.mappings().all()]

    async def _search_in_python(
        self, hub_ids: list[UUID], query_vec: list[float], dim: int
    ) -> list[dict[str, Any]]:
        """The same ranking without pgvector, for SQLite (local development, tests).

        Loads every candidate chunk and scores it here, so it only suits small
        knowledge bases; production runs on Postgres and never takes this path.
        """
        result = await self.session.scalars(
            select(PageChunk).where(PageChunk.hub_id.in_(hub_ids), PageChunk.dimension == dim)
        )
        scored = [
            (cosine_distance(query_vec, chunk.embedding), chunk)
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
            for score, chunk in scored[: self.top_k]
        ]

    def _get_relevant_documents(self, query: str, *, run_manager: Any = None) -> list[Document]:
        raise NotImplementedError("Use _aget_relevant_documents (async)")


def _source_type_value(source_type: Any) -> str:
    """Raw SQL yields the enum's text; the ORM yields the enum member."""
    return getattr(source_type, "value", source_type)
