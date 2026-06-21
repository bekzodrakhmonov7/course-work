"""dynamic_embedding_dimensions

Revision ID: m2n3o4p5q6r7
Revises: bff8ae713bbf
Create Date: 2026-06-20
"""

from alembic import op
import sqlalchemy as sa

try:
    from pgvector.sqlalchemy import Vector as PGVector
except ImportError:
    PGVector = None

revision = "m2n3o4p5q6r7"
down_revision = "bff8ae713bbf"
branch_labels = None
depends_on = None


def upgrade() -> None:
    dialect = op.get_context().dialect.name

    # Drop old HNSW index (if exists) — HNSW is limited to 2000 dims.
    op.drop_index("ix_page_chunks_embedding", table_name="page_chunks", if_exists=True)

    # Drop old embedding column and add new one with max dimension (4096).
    # The vector type itself supports up to 16,000 dims; the 2000 limit is HNSW-only.
    op.drop_column("page_chunks", "embedding")

    if dialect == "postgresql" and PGVector is not None:
        op.add_column("page_chunks", sa.Column("embedding", PGVector(4096), nullable=True))
    else:
        op.add_column("page_chunks", sa.Column("embedding", sa.Text(), nullable=True))

    # Add dimension column for filtering queries by the active model's dimension.
    op.add_column("page_chunks", sa.Column("dimension", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_page_chunks_dimension"), "page_chunks", ["dimension"], unique=False)


def downgrade() -> None:
    dialect = op.get_context().dialect.name

    op.drop_index(op.f("ix_page_chunks_dimension"), table_name="page_chunks")
    op.drop_column("page_chunks", "dimension")
    op.drop_column("page_chunks", "embedding")

    if dialect == "postgresql" and PGVector is not None:
        op.add_column("page_chunks", sa.Column("embedding", PGVector(1536), nullable=True))
    else:
        op.add_column("page_chunks", sa.Column("embedding", sa.Text(), nullable=True))

    if dialect == "postgresql" and PGVector is not None:
        op.create_index(
            "ix_page_chunks_embedding",
            "page_chunks",
            ["embedding"],
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        )
