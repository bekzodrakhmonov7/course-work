"""invented passage numbers: a question record keeps the numbers in square brackets of its answer that matched no
passage given

The records made before kept none.

Undone, the list is dropped.

Revision ID: 0033
Revises: 0032
Create Date: 2026-11-20
"""

import sqlalchemy as sa
from alembic import op


revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('question_records', sa.Column('invented', sa.JSON(), nullable=True))
    op.execute("UPDATE question_records SET invented = '[]'")
    op.alter_column('question_records', 'invented', nullable=False)


def downgrade() -> None:
    op.drop_column('question_records', 'invented')
