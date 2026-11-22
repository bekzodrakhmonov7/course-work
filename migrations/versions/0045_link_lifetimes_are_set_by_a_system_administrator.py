"""link lifetimes are set by a system administrator: the table link_lifetimes, and a reset link keeps when it was sent

How long an invitation link and a reset link work was fixed at 72 hours and one hour; one row of `link_lifetimes`
now holds what a system administrator set, and none means those two still hold. Asking for a reset link again within
a minute was told from its expiry less the fixed hour; with the hour no longer fixed, `password_resets.sent_at` keeps
when it was emailed, an existing link's being its expiry less that hour.

Undone, the table and the column are dropped.

Revision ID: 0045
Revises: 0044
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op


revision = '0045'
down_revision = '0044'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'link_lifetimes',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('invitation_hours', sa.Integer(), nullable=False),
        sa.Column('reset_link_hours', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.add_column('password_resets', sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE password_resets SET sent_at = expires_at - interval '1 hour'")
    op.alter_column('password_resets', 'sent_at', nullable=False)


def downgrade() -> None:
    op.drop_column('password_resets', 'sent_at')
    op.drop_table('link_lifetimes')
