"""answers are built from quotes: an answer keeps its parts, a question record the quotes shown

An answer of the assistant keeps its parts in order, each verified sentence with its quote numbers and the quotes it
showed, each with its verbatim text and the version of its passage (docs/adr/0023). A question record keeps the quotes
the answer showed. An answer or a record made before gets neither and reads as before.

Undone, both are dropped.

Revision ID: 0054
Revises: 0053
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op


revision = '0054'
down_revision = '0053'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chat_messages', sa.Column('parts', sa.JSON(), nullable=True))
    op.add_column('question_records', sa.Column('quotes', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('question_records', 'quotes')
    op.drop_column('chat_messages', 'parts')
