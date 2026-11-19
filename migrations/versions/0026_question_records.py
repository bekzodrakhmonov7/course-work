"""question records: every question asked in a chat session leaves one, never changed

None is made for the questions asked before: the table starts empty.

Undone, the records are dropped.

Revision ID: 0026
Revises: 0025
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'question_records',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('asker_id', sa.Uuid(), nullable=False),
        sa.Column('hub_id', sa.Uuid(), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('found', sa.JSON(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('model', sa.String(length=255), nullable=True),
        sa.Column('asked_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('took_ms', sa.Integer(), nullable=False),
        sa.Column(
            'end',
            sa.Enum('answered', 'failed', 'stopped', name='questionend', native_enum=False, length=16),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['asker_id'], ['users.id']),
        sa.ForeignKeyConstraint(['hub_id'], ['hubs.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_question_records_hub_id'), 'question_records', ['hub_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_question_records_hub_id'), table_name='question_records')
    op.drop_table('question_records')
