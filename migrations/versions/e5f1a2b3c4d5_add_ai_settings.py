"""add_ai_settings

Revision ID: e5f1a2b3c4d5
Revises: d8f0b2c3a4e5
Create Date: 2026-06-19
"""

from alembic import op
import sqlalchemy as sa


revision = "e5f1a2b3c4d5"
down_revision = "d8f0b2c3a4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_ai_settings",
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("llm_provider", sa.String(length=50), nullable=True),
        sa.Column("llm_model", sa.String(length=100), nullable=True),
        sa.Column("llm_api_key_enc", sa.Text(), nullable=True),
        sa.Column("llm_base_url", sa.Text(), nullable=True),
        sa.Column("llm_temperature", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), onupdate=sa.text("now()")),
    )

    op.create_table(
        "system_ai_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("embedding_provider", sa.String(length=50), nullable=True),
        sa.Column("embedding_model", sa.String(length=100), nullable=True),
        sa.Column("embedding_api_key_enc", sa.Text(), nullable=True),
        sa.Column("embedding_base_url", sa.Text(), nullable=True),
        sa.Column("embedding_dim", sa.Integer(), nullable=False, server_default="1536"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), onupdate=sa.text("now()")),
        sa.CheckConstraint("id = 1", name="chk_system_ai_settings_singleton"),
    )


def downgrade() -> None:
    op.drop_table("system_ai_settings")
    op.drop_table("user_ai_settings")
