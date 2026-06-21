"""remove_ai_default_fields

Revision ID: g7h8i9j0k1l2
Revises: 2656ea9d2f48
Create Date: 2026-06-20
"""

from alembic import op
import sqlalchemy as sa


revision = "g7h8i9j0k1l2"
down_revision = "2656ea9d2f48"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("user_ai_settings", "llm_base_url")
    op.drop_column("user_ai_settings", "llm_temperature")
    op.drop_column("system_ai_settings", "embedding_base_url")
    op.drop_column("system_ai_settings", "embedding_dim")


def downgrade() -> None:
    op.add_column(
        "system_ai_settings",
        sa.Column("embedding_dim", sa.Integer(), nullable=False, server_default="1536"),
    )
    op.add_column(
        "system_ai_settings",
        sa.Column("embedding_base_url", sa.Text(), nullable=True),
    )
    op.add_column(
        "user_ai_settings",
        sa.Column("llm_temperature", sa.Float(), nullable=True),
    )
    op.add_column(
        "user_ai_settings",
        sa.Column("llm_base_url", sa.Text(), nullable=True),
    )
