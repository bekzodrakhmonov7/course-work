"""archived hubs: when a hub was archived and by whom

Both are empty for a hub that is not archived; bringing a hub back empties
them again. The hub stays archived if the user who archived it is deleted.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('hubs', sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('hubs', sa.Column('archived_by_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'hubs_archived_by_id_fkey', 'hubs', 'users', ['archived_by_id'], ['id'], ondelete='SET NULL'
    )


def downgrade() -> None:
    op.drop_constraint('hubs_archived_by_id_fkey', 'hubs', type_='foreignkey')
    op.drop_column('hubs', 'archived_by_id')
    op.drop_column('hubs', 'archived_at')
