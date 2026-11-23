"""passages are found through an HNSW index: page_chunks_embedding_hnsw on page_chunks.embedding

Now that passage vectors are 1024 wide (0048), within pgvector's limit for an index (2000), the nearest passages by
cosine distance are found through an HNSW index instead of by reading every vector. Building it reads every passage
once.

Undone, the index is dropped.

Revision ID: 0049
Revises: 0048
Create Date: 2026-11-23
"""

from alembic import op


revision = '0049'
down_revision = '0048'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        'page_chunks_embedding_hnsw',
        'page_chunks',
        ['embedding'],
        postgresql_using='hnsw',
        postgresql_ops={'embedding': 'vector_cosine_ops'},
    )


def downgrade() -> None:
    op.drop_index('page_chunks_embedding_hnsw', table_name='page_chunks')
