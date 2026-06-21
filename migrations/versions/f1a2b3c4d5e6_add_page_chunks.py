"""add_page_chunks

Revision ID: f1a2b3c4d5e6
Revises: e5f1a2b3c4d5
Create Date: 2026-06-20
"""

import uuid

from alembic import op
import sqlalchemy as sa

try:
    from pgvector.sqlalchemy import Vector as PGVector
except ImportError:
    PGVector = None

revision = "f1a2b3c4d5e6"
down_revision = "e5f1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    dialect = op.get_context().dialect.name

    if dialect == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # Hardcoded 1536 — this migration is superseded by m2n3o4p5q6r7 which
    # changes the column to PGVector(4096). The initial dim only needs to
    # be valid for the CREATE COLUMN statement.
    dim = 1536

    op.create_table(
        "page_chunks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column("page_id", sa.Uuid(as_uuid=True), sa.ForeignKey("pages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hub_id", sa.Uuid(as_uuid=True), sa.ForeignKey("hubs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "source_type",
            sa.Enum("page", "attachment", name="chunk_source_type"),
            nullable=False,
            server_default="page",
        ),
        sa.Column("attachment_id", sa.Uuid(as_uuid=True), sa.ForeignKey("attachments.id", ondelete="CASCADE"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), onupdate=sa.text("now()")),
    )

    # Add embedding column with pgvector on Postgres, or plain Text on SQLite
    if dialect == "postgresql" and PGVector is not None:
        op.add_column("page_chunks", sa.Column("embedding", PGVector(dim), nullable=True))
    else:
        op.add_column("page_chunks", sa.Column("embedding", sa.Text(), nullable=True))

    # Indexes
    op.create_index(op.f("ix_page_chunks_page_id"), "page_chunks", ["page_id"], unique=False)
    op.create_index(op.f("ix_page_chunks_hub_id"), "page_chunks", ["hub_id"], unique=False)
    op.create_index(op.f("ix_page_chunks_attachment_id"), "page_chunks", ["attachment_id"], unique=False)

    if dialect == "postgresql" and PGVector is not None:
        op.create_index(
            "ix_page_chunks_embedding",
            "page_chunks",
            ["embedding"],
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        )


def downgrade() -> None:
    op.drop_index("ix_page_chunks_embedding", table_name="page_chunks", if_exists=True)
    op.drop_index(op.f("ix_page_chunks_attachment_id"), table_name="page_chunks")
    op.drop_index(op.f("ix_page_chunks_hub_id"), table_name="page_chunks")
    op.drop_index(op.f("ix_page_chunks_page_id"), table_name="page_chunks")
    op.drop_table("page_chunks")
    op.execute("DROP TYPE IF EXISTS chunk_source_type")
