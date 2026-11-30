"""a question record keeps its removed sentences

A question record keeps the sentences of its answer that were removed, each with its text, the quotes it named and why
it was removed (docs/adr/0023). A record made before gets none and reads as before.

Undone, they are dropped.

Revision ID: 0055
Revises: 0054
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op


revision = '0055'
down_revision = '0054'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('question_records', sa.Column('removed', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('question_records', 'removed')
