"""grounded answer: an answer keeps whether it names a passage, and a question record the passages its answer named

The answers stored before are "not stated", and the records made before named none.

Undone, both are dropped.

Revision ID: 0032
Revises: 0031
Create Date: 2026-11-20
"""

import sqlalchemy as sa
from alembic import op


revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chat_messages', sa.Column('grounded', sa.Boolean(), nullable=True))
    op.add_column('question_records', sa.Column('named', sa.JSON(), nullable=True))
    op.execute("UPDATE question_records SET named = '[]'")
    op.alter_column('question_records', 'named', nullable=False)


def downgrade() -> None:
    op.drop_column('question_records', 'named')
    op.drop_column('chat_messages', 'grounded')
