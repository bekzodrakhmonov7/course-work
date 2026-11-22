"""a membership keeps who gave its hub role: the column hub_memberships.granted_by

Each hub role given from now on names its giver, a hub administrator or a system administrator naming one; when it was
given is the membership's `updated_at`. Memberships from before are left without one, as their giver is not known.

Undone, the column is dropped.

Revision ID: 0046
Revises: 0045
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op


revision = '0046'
down_revision = '0045'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('hub_memberships', sa.Column('granted_by', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'hub_memberships_granted_by_fkey', 'hub_memberships', 'users', ['granted_by'], ['id'], ondelete='SET NULL'
    )


def downgrade() -> None:
    op.drop_constraint('hub_memberships_granted_by_fkey', 'hub_memberships', type_='foreignkey')
    op.drop_column('hub_memberships', 'granted_by')
