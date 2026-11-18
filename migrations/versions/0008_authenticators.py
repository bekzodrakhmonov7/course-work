"""authenticators: a user ties an authenticator app to their account for two-step sign-in

A user has at most one authenticator, so the user is the key of the row. The
secret is stored encrypted. The row is a pending set-up until a first code is
accepted, which `confirmed_at` records; `last_accepted_step` is the time step
of the last accepted code, so that each code passes once.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'authenticators',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('secret_encrypted', sa.String(length=255), nullable=False),
        sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_accepted_step', sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id'),
    )


def downgrade() -> None:
    op.drop_table('authenticators')
