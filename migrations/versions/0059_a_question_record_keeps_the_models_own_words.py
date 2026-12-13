"""a question record keeps the model's own words of an answer that ended "not found"

An answer that showed no quote ends "not found", unanswered, and its record's answer is the sentence of "not found" the
asker saw: the record keeps what the answering model wrote apart, so that the model's own sentences can be rated. A
record made before gets none.

Undone, it is dropped.

Revision ID: 0059
Revises: 0058
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op


revision = '0059'
down_revision = '0058'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('question_records', sa.Column('model_answer', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('question_records', 'model_answer')
