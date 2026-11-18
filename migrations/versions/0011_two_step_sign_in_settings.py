"""two-step sign-in settings: the wiki-wide two-step sign-in requirement

The wiki's first setting kept in the database. One row at most, with id 1;
while there is none the requirement is `optional`.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'two_step_sign_in_settings',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('requirement', sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    op.drop_table('two_step_sign_in_settings')
