"""the marks of replaced models are dropped

A model change is recorded only when it changes something, in the record of
security events; a hub no longer keeps marks of the models a switched-off
provider replaced.

Undone, the marks come back empty.

Revision ID: 0036
Revises: 0035
Create Date: 2026-11-21
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = '0036'
down_revision = '0035'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column('hubs', 'replaced_models')


def downgrade() -> None:
    op.add_column('hubs', sa.Column('replaced_models', postgresql.JSONB(), server_default='[]', nullable=False))
