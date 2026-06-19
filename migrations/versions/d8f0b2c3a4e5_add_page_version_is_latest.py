"""add_page_version_is_latest

Revision ID: d8f0b2c3a4e5
Revises: c7e9a1b2d3e4
Create Date: 2026-06-19
"""

from alembic import op
import sqlalchemy as sa


revision = "d8f0b2c3a4e5"
down_revision = "c7e9a1b2d3e4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Add is_latest column (defaults to false for safety until backfilled).
    op.add_column(
        "page_versions",
        sa.Column(
            "is_latest",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    # 2. Backfill: mark the highest-version_number row per page as latest.
    #    SQLite/Postgres both support this correlated subquery.
    op.execute(
        "UPDATE page_versions SET is_latest = ("
        "  version_number = ("
        "    SELECT max(pv2.version_number) FROM page_versions pv2 "
        "    WHERE pv2.page_id = page_versions.page_id"
        "  )"
        ")"
    )

    # 3. Indexes for the two common access patterns.
    op.create_index(
        op.f("ix_page_versions_is_latest"),
        "page_versions",
        ["is_latest"],
        unique=False,
    )
    op.create_index(
        "ix_page_versions_page_is_latest",
        "page_versions",
        ["page_id", "is_latest"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_page_versions_page_is_latest", table_name="page_versions")
    op.drop_index(op.f("ix_page_versions_is_latest"), table_name="page_versions")
    op.drop_column("page_versions", "is_latest")
