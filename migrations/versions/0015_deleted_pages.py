"""deleted pages: deleting a page records a deletion that the page and the pages under it point at

A deletion keeps the hub, who deleted, when, whether that person was a hub
administrator of the hub, and until when its pages can be restored. A page is
deleted while it points at one. Downgrading erases the deleted pages, as
deleting a page did before.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'deletions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('hub_id', sa.Uuid(), nullable=False),
        sa.Column('deleted_by_id', sa.Uuid(), nullable=True),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('by_hub_administrator', sa.Boolean(), nullable=False),
        sa.Column('restorable_until', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['hub_id'], ['hubs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deleted_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_deletions_hub_id'), 'deletions', ['hub_id'])
    op.add_column('pages', sa.Column('deletion_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('pages_deletion_id_fkey', 'pages', 'deletions', ['deletion_id'], ['id'])
    op.create_index(op.f('ix_pages_deletion_id'), 'pages', ['deletion_id'])


def downgrade() -> None:
    # The pages under a deleted page are deleted too, so erasing the deleted
    # pages takes no page that is not deleted along through ON DELETE CASCADE.
    op.execute('DELETE FROM pages WHERE deletion_id IS NOT NULL')
    op.drop_index(op.f('ix_pages_deletion_id'), table_name='pages')
    op.drop_constraint('pages_deletion_id_fkey', 'pages', type_='foreignkey')
    op.drop_column('pages', 'deletion_id')
    op.drop_index(op.f('ix_deletions_hub_id'), table_name='deletions')
    op.drop_table('deletions')
