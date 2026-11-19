"""period of restoring: for how many days a deleted page can be restored, one for the whole wiki

One row at most, with id 1; while there is none the period is 30 days. A
deletion keeps the date it was given, so changing or dropping the period
leaves the deletions as they are.

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'period_of_restoring',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('days', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    op.drop_table('period_of_restoring')
