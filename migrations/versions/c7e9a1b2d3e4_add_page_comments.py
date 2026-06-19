"""add_page_comments

Revision ID: c7e9a1b2d3e4
Revises: 2a1b3c4d5e6f
Create Date: 2026-06-18
"""

from alembic import op
import sqlalchemy as sa


revision = "c7e9a1b2d3e4"
down_revision = "2a1b3c4d5e6f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "page_comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("page_id", sa.Uuid(), nullable=False),
        sa.Column("parent_comment_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["page_id"], ["pages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["parent_comment_id"], ["page_comments.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_page_comments_page_id"), "page_comments", ["page_id"], unique=False
    )
    op.create_index(
        op.f("ix_page_comments_parent_comment_id"),
        "page_comments",
        ["parent_comment_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_page_comments_created_by_id"),
        "page_comments",
        ["created_by_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_page_comments_created_by_id"), table_name="page_comments"
    )
    op.drop_index(
        op.f("ix_page_comments_parent_comment_id"), table_name="page_comments"
    )
    op.drop_index(op.f("ix_page_comments_page_id"), table_name="page_comments")
    op.drop_table("page_comments")
