"""a question record says whether its answer was cut: question_records.answer_cut

Every answering model is asked for at most `ANSWER_ROOM_TOKENS` tokens of answer; an answer that reaches them ends
there, its last sentence unfinished and not shown, and its question record says so. A record made before is not cut.

Undone, the column is dropped.

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-14
"""

import sqlalchemy as sa
from alembic import op


revision = '0069'
down_revision = '0068'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'question_records', sa.Column('answer_cut', sa.Boolean(), server_default='false', nullable=False)
    )


def downgrade() -> None:
    op.drop_column('question_records', 'answer_cut')
