"""AI notice acknowledgments: each "I understand" of a user, with when and which notice they were shown

None is made for the users already there: the table starts empty.

Undone, the acknowledgments are dropped.

Revision ID: 0034
Revises: 0033
Create Date: 2026-11-21
"""

import sqlalchemy as sa
from alembic import op


revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'ai_notice_acknowledgments',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('kept_days', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_ai_notice_acknowledgments_user_id'), 'ai_notice_acknowledgments', ['user_id']
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_ai_notice_acknowledgments_user_id'), table_name='ai_notice_acknowledgments')
    op.drop_table('ai_notice_acknowledgments')
