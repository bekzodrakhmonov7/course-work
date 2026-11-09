"""mark_latest_page_version

Revision ID: s7t8u9v3w1x2
Revises: r6s7t8u9v2w0
Create Date: 2026-11-10

Data only. The starter page used to be created with its single version not
marked as latest, so that version showed no "latest" badge and could be
"restored" onto itself. For every page that has versions but no latest one,
mark the highest-numbered version as latest. Pages that already have a latest
version are left alone.
"""

from alembic import op

revision = "s7t8u9v3w1x2"
down_revision = "r6s7t8u9v2w0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE page_versions SET is_latest = true "
        "WHERE version_number = ("
        "  SELECT max(newest.version_number) FROM page_versions newest "
        "  WHERE newest.page_id = page_versions.page_id"
        ") "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM page_versions marked "
        "  WHERE marked.page_id = page_versions.page_id AND marked.is_latest"
        ")"
    )


def downgrade() -> None:
    # The repaired rows cannot be told apart from rows that were always correct.
    pass
