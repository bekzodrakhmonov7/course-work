"""provider of passages: a passage names the provider of the model that made it

Two providers may register models of one name, so the model's name alone does
not say which made a passage. Passages made before name no provider: they are
of another model than any hub's until a rebuild replaces them.

Undone, passages forget their provider.

Revision ID: 0027
Revises: 0026
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('page_chunks', sa.Column('embedding_provider', sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column('page_chunks', 'embedding_provider')
