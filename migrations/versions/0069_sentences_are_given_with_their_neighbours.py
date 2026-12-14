"""sentences are given with their neighbours: assistant_settings.neighbours_each_side, question_records.given_as

The answering model may be given, with each sentence chosen by the reranking model's score, the sentences next to it
in its passage (spec "complex questions", candidate 4). How many to each side is a wiki-wide setting of the assistant
beside the sentences given; what a system administrator set before keeps its values and gets none of them, not the
default of two, until a system administrator sets them. A question record marks each sentence given as chosen or
neighbour, in the order of its reranking scores, the order of the quote numbers; a record made before has no marks and
is not changed.

Undone, both are dropped: the settings as they were set and every question record stay.

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op


revision = '0069'
down_revision = '0068'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'assistant_settings', sa.Column('neighbours_each_side', sa.Integer(), server_default='0', nullable=False)
    )
    op.add_column('question_records', sa.Column('given_as', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('question_records', 'given_as')
    op.drop_column('assistant_settings', 'neighbours_each_side')
