"""current page version: a page points at the version answers come from, and passages name their page version

The newest version of every page becomes its current version, and every
existing version is marked as having been current: until now every reader saw
each of them. The passages of a page's text are tied to its current version,
which is the text they were made from, and keep answering.

Undone, a page forgets its current version and its versions whether they were
current; the passages stay. Work that was skipped is recorded as done.

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('current_version_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'fk_pages_current_version_id', 'pages', 'page_versions', ['current_version_id'], ['id']
    )
    op.add_column(
        'page_versions',
        sa.Column('has_been_current', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    )
    op.add_column('page_chunks', sa.Column('page_version_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'page_chunks_page_version_id_fkey', 'page_chunks', 'page_versions',
        ['page_version_id'], ['id'], ondelete='CASCADE',
    )
    op.create_index(op.f('ix_page_chunks_page_version_id'), 'page_chunks', ['page_version_id'])

    op.execute(
        "UPDATE pages SET current_version_id = ("
        "SELECT v.id FROM page_versions v WHERE v.page_id = pages.id ORDER BY v.version_number DESC LIMIT 1)"
    )
    op.execute("UPDATE page_versions SET has_been_current = true")
    op.execute(
        "UPDATE page_chunks SET page_version_id = pages.current_version_id FROM pages "
        "WHERE pages.id = page_chunks.page_id AND page_chunks.source_type = 'page'"
    )


def downgrade() -> None:
    op.execute("UPDATE indexing_work SET state = 'done' WHERE state = 'skipped'")
    op.drop_index(op.f('ix_page_chunks_page_version_id'), table_name='page_chunks')
    op.drop_constraint('page_chunks_page_version_id_fkey', 'page_chunks', type_='foreignkey')
    op.drop_column('page_chunks', 'page_version_id')
    op.drop_column('page_versions', 'has_been_current')
    op.drop_constraint('fk_pages_current_version_id', 'pages', type_='foreignkey')
    op.drop_column('pages', 'current_version_id')
