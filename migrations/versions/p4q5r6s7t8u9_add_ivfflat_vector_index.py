"""add_vector_index_note

Revision ID: p4q5r6s7t8u9
Revises: n3o4p5q6r8s9
Create Date: 2026-06-21

Intended to add an IVFFlat index on page_chunks.embedding, but pgvector
limits both HNSW and IVFFlat to 2000 dimensions for the `vector` type.
Our column is PGVector(4096) to support models like Gemini (3072 dims),
so no approximate index can be created without truncating embeddings.

For wiki-scale knowledge bases (thousands of chunks, not millions), exact
KNN with the existing B-tree index on `dimension` is adequate. The
retriever already filters `WHERE dimension = :dim` before the cosine
scan, so only same-model rows are compared.

If scale becomes an issue, options include:
  - Reduce MAX_EMBEDDING_DIM to 2000 and use HNSW (truncates >2000-dim models)
  - Switch to halfvec(4000) for HNSW (halves float precision)
  - Use a separate ANN service (Pinecone, Weaviate, etc.)
"""

from alembic import op

revision = "p4q5r6s7t8u9"
down_revision = "n3o4p5q6r8s9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # No-op: IVFFlat/HNSW cannot index vectors > 2000 dimensions.
    # Exact KNN is used instead (ORDER BY embedding <=> :query_vec LIMIT :k).
    pass


def downgrade() -> None:
    pass
