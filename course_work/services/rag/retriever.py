"""Custom LangChain BaseRetriever over PageChunk (pgvector) with hub RBAC."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from langchain_core.callbacks import Callbacks
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pgvector import Vector
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_accessible_hub_ids
from course_work.models import MAX_EMBEDDING_DIM, User
from course_work.services.ai.factory import get_current_embedding_dimension, get_system_embedding


from pydantic import ConfigDict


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
        embedding_model = await get_system_embedding(self.session)
        if embedding_model is None:
            return []

        query_vec_raw = await embedding_model.aembed_query(query)
        dim = await get_current_embedding_dimension(self.session)
        if dim is None:
            dim = len(query_vec_raw)
        query_vec = _pad_vector(query_vec_raw)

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
        rows = result.mappings().all()

        docs: list[Document] = []
        for row in rows:
            docs.append(
                Document(
                    page_content=row["content"],
                    metadata={
                        "chunk_id": str(row["id"]),
                        "page_id": str(row["page_id"]),
                        "hub_id": str(row["hub_id"]),
                        "chunk_index": row["chunk_index"],
                        "source_type": row["source_type"],
                        "attachment_id": str(row["attachment_id"]) if row["attachment_id"] else None,
                        "score": float(row["score"]),
                    },
                )
            )
        return docs

    def _get_relevant_documents(self, query: str, *, run_manager: Any = None) -> list[Document]:
        raise NotImplementedError("Use _aget_relevant_documents (async)")
