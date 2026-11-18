"""failed sign-ins: five in a row close sign-in for an email address

One row per email address that has failed sign-ins, whether or not a user
stands behind it, so the address is the key and not a user (ADR-0009).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'failed_sign_ins',
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('failures', sa.Integer(), nullable=False),
        sa.Column('first_failed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('email'),
    )


def downgrade() -> None:
    op.drop_table('failed_sign_ins')
