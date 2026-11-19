"""not found: a question record keeps why its question ended "not found"

The records made before ended otherwise and have no reason.

Undone, the reasons are dropped.

Revision ID: 0027
Revises: 0026
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'question_records',
        sa.Column(
            'reason',
            sa.Enum('unrelated', 'unanswered', name='notfoundreason', native_enum=False, length=16),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column('question_records', 'reason')
