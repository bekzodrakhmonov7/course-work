"""keeping question records: each record keeps the time until which it is kept, from one period for the whole wiki

The period is not set: it is 180 days until a system administrator sets it. A record made before is kept 180 days
from when its question was asked.

Undone, the period and each record's time are dropped; the records stay.

Revision ID: 0028
Revises: 0027
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'question_records_period',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('days', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.add_column('question_records', sa.Column('kept_until', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE question_records SET kept_until = asked_at + interval '180 days'")
    op.alter_column('question_records', 'kept_until', nullable=False)
    op.create_index(op.f('ix_question_records_kept_until'), 'question_records', ['kept_until'])


def downgrade() -> None:
    op.drop_index(op.f('ix_question_records_kept_until'), table_name='question_records')
    op.drop_column('question_records', 'kept_until')
    op.drop_table('question_records_period')
