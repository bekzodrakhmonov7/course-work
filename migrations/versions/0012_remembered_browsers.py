"""remembered browsers: browsers a user is not asked for a code in, for a time (ADR-0011)

Only the hash of the token a browser keeps is stored, with the time the
browser was remembered. Whether it still counts is worked out from that time.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'remembered_browsers',
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('remembered_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('token_hash'),
    )
    op.create_index(op.f('ix_remembered_browsers_user_id'), 'remembered_browsers', ['user_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_remembered_browsers_user_id'), table_name='remembered_browsers')
    op.drop_table('remembered_browsers')
