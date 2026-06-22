"""drop_removed_entities

Revision ID: r6s7t8u9v2w0
Revises: q5r6s7t8u9v1
Create Date: 2026-06-22

Drops 6 tables that were removed from the data model:
  - groups, group_members, hub_group_permissions (group-based RBAC)
  - page_comments (threaded comments)
  - user_ai_settings, system_ai_settings (AI config → env-only)
"""

from alembic import op

revision = "r6s7t8u9v2w0"
down_revision = "q5r6s7t8u9v1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("hub_group_permissions")
    op.drop_table("group_members")
    op.drop_table("groups")
    op.drop_table("page_comments")
    op.drop_table("user_ai_settings")
    op.drop_table("system_ai_settings")


def downgrade() -> None:
    # Recreating these tables is non-trivial; the models no longer exist.
    # If you need to roll back, restore the model definitions first.
    pass
