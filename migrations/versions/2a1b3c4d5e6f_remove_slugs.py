"""remove_slugs

Revision ID: 2a1b3c4d5e6f
Revises: 3ae88b2d5cd0
Create Date: 2026-06-16
"""

from alembic import op
import sqlalchemy as sa

revision = "2a1b3c4d5e6f"
down_revision = "3ae88b2d5cd0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_pages_hub_slug", "pages", type_="unique")
    op.drop_index("ix_hubs_slug", table_name="hubs")
    op.drop_column("hubs", "slug")
    op.drop_column("pages", "slug")


def downgrade() -> None:
    op.add_column("hubs", sa.Column("slug", sa.String(100), nullable=True))
    op.add_column("pages", sa.Column("slug", sa.String(120), nullable=True))
    op.execute("UPDATE hubs SET slug = 'hub-' || replace(gen_random_uuid()::text, '-', '') WHERE slug IS NULL")
    op.execute("UPDATE pages SET slug = 'page-' || replace(gen_random_uuid()::text, '-', '') WHERE slug IS NULL")
    op.alter_column("hubs", "slug", nullable=False)
    op.alter_column("pages", "slug", nullable=False)
    op.create_index("ix_hubs_slug", "hubs", ["slug"], unique=True)
    op.create_unique_constraint("uq_pages_hub_slug", "pages", ["hub_id", "slug"])
