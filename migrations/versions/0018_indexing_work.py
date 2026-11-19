"""indexing work: every page version is written with a row of indexing work, which the worker takes

Every existing page version is given work that is done: its page was indexed
by the background task that did this until now, and nothing waits for it.

Undone, the work is forgotten; whatever was still waiting is not indexed.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'indexing_work',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('page_version_id', sa.Uuid(), nullable=False),
        sa.Column(
            'state',
            sa.Enum('queued', 'indexing', 'done', 'failed', name='indexingstate', native_enum=False, length=16),
            nullable=False,
        ),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('due_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('failure', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['page_version_id'], ['page_versions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_indexing_work_page_version_id'), 'indexing_work', ['page_version_id'])
    op.create_index('ix_indexing_work_state_due_at', 'indexing_work', ['state', 'due_at'])
    op.execute(
        "INSERT INTO indexing_work (id, page_version_id, state, attempts, due_at) "
        "SELECT gen_random_uuid(), id, 'done', 1, created_at FROM page_versions"
    )


def downgrade() -> None:
    op.drop_index('ix_indexing_work_state_due_at', table_name='indexing_work')
    op.drop_index(op.f('ix_indexing_work_page_version_id'), table_name='indexing_work')
    op.drop_table('indexing_work')
