"""period of remembered browsers: for how many days a browser is remembered (ADR-0011)

Kept with the two-step sign-in requirement. Seven days until a system
administrator sets another; empty while remembering is switched off.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'two_step_sign_in_settings',
        sa.Column('remembered_browser_days', sa.Integer(), server_default='7', nullable=True),
    )


def downgrade() -> None:
    op.drop_column('two_step_sign_in_settings', 'remembered_browser_days')
