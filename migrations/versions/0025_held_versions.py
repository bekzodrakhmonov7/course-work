"""held versions: the content scan holds a flagged version until a hub administrator approves or rejects it

The work of a flagged version keeps what the scan matched, each fragment with
the passage it stood in; it records whether a hub administrator approved the
version, and the note of one who rejected it. No existing work was held.

Undone, held and rejected work ends as failed, so that the versions stay out
of answers and on the "needs attention" list.

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('indexing_work', sa.Column('fragments', sa.JSON(), nullable=True))
    op.add_column('indexing_work', sa.Column('approved', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('indexing_work', sa.Column('note', sa.Text(), nullable=True))


def downgrade() -> None:
    op.execute(
        "UPDATE indexing_work SET state = 'failed', failure = 'Held by the content scan.' "
        "WHERE state IN ('held', 'rejected')"
    )
    op.drop_column('indexing_work', 'note')
    op.drop_column('indexing_work', 'approved')
    op.drop_column('indexing_work', 'fragments')
