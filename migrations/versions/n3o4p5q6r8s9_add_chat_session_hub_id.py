"""add_chat_session_hub_id

Revision ID: n3o4p5q6r8s9
Revises: m2n3o4p5q6r7
Create Date: 2026-06-20
"""

from alembic import op
import sqlalchemy as sa

revision = "n3o4p5q6r8s9"
down_revision = "m2n3o4p5q6r7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_sessions", sa.Column("hub_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_chat_sessions_hub_id_hubs"),
        "chat_sessions",
        "hubs",
        ["hub_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_chat_sessions_hub_id"), "chat_sessions", ["hub_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_chat_sessions_hub_id"), table_name="chat_sessions")
    op.drop_constraint(op.f("fk_chat_sessions_hub_id_hubs"), "chat_sessions", type_="foreignkey")
    op.drop_column("chat_sessions", "hub_id")
