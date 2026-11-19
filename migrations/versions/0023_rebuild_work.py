"""rebuild work: indexing work may rebuild a current version, and passages name the model that made them

A row of indexing work is either for a new version, which it makes current, or
a rebuild of a version that is already current, which makes its passages again
and leaves it current.

Every current version of a searchable type is given rebuild work: its passages
were made before this work, the passages of a page with the page's title, and
answer until the rebuild replaces them. Passages made before name no model.

Undone, rebuild work is forgotten and passages forget their model.

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None

# The searchable attachment types when this migration was written (course_work/services/attachments/_types.py).
_SEARCHABLE = (
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'text/plain',
    'text/markdown',
    'text/csv',
    'application/json',
    'application/x-yaml',
)


def upgrade() -> None:
    op.add_column('indexing_work', sa.Column('rebuild', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('page_chunks', sa.Column('embedding_model', sa.String(length=255), nullable=True))

    op.execute(
        "INSERT INTO indexing_work (id, page_version_id, rebuild, state, attempts, due_at) "
        "SELECT gen_random_uuid(), current_version_id, true, 'queued', 0, now() FROM pages "
        "WHERE current_version_id IS NOT NULL"
    )
    op.execute(
        sa.text(
            "INSERT INTO indexing_work (id, attachment_version_id, rebuild, state, attempts, due_at) "
            "SELECT gen_random_uuid(), v.id, true, 'queued', 0, now() "
            "FROM attachments a JOIN attachment_versions v ON v.id = a.current_version_id "
            "WHERE v.content_type IN :searchable"
        ).bindparams(sa.bindparam('searchable', _SEARCHABLE, expanding=True))
    )


def downgrade() -> None:
    op.execute("DELETE FROM indexing_work WHERE rebuild")
    op.drop_column('page_chunks', 'embedding_model')
    op.drop_column('indexing_work', 'rebuild')
