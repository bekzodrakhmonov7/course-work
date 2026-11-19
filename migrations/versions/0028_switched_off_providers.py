"""switched-off providers: a system administrator switches a cloud provider off and on

A provider with no row is switched on, so every provider is switched on after
the migration. A hub remembers the models replaced because their provider was
switched off; none has any yet.

Undone, every provider is switched on again and hubs forget what was replaced.

Revision ID: 0028
Revises: 0027
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'switched_off_providers',
        sa.Column('provider', sa.String(length=200), primary_key=True),
        sa.Column('switched_off_by_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('switched_off_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.add_column('hubs', sa.Column('replaced_models', postgresql.JSONB(), server_default='[]', nullable=False))


def downgrade() -> None:
    op.drop_column('hubs', 'replaced_models')
    op.drop_table('switched_off_providers')
