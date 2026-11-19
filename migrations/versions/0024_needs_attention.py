"""needs attention: a hub administrator may take a failed version off the "needs attention" list

The work that failed records whether it was taken off the list; no existing
failure was.

Undone, every failure is on the list again.

Revision ID: 0024
Revises: 0023
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'indexing_work',
        sa.Column('taken_off_the_list', sa.Boolean(), server_default='false', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('indexing_work', 'taken_off_the_list')
