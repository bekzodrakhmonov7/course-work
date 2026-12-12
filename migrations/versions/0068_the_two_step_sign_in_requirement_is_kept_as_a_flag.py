"""the two-step sign-in requirement is kept as a flag: two_step_sign_in_settings.required

The requirement was kept as the text "required" or "optional". It is now a boolean, `required`, a wiki-wide setting
like the others (`course_work.services.wiki_wide_settings`); what was set is carried over.

Undone, the text comes back from the flag.

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op


revision = '0068'
down_revision = '0067'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'two_step_sign_in_settings',
        sa.Column('required', sa.Boolean(), server_default='false', nullable=False),
    )
    op.execute("UPDATE two_step_sign_in_settings SET required = (requirement = 'required')")
    op.drop_column('two_step_sign_in_settings', 'requirement')


def downgrade() -> None:
    op.add_column(
        'two_step_sign_in_settings',
        sa.Column('requirement', sa.String(length=16), server_default='optional', nullable=False),
    )
    op.execute(
        "UPDATE two_step_sign_in_settings SET requirement = CASE WHEN required THEN 'required' ELSE 'optional' END"
    )
    op.alter_column('two_step_sign_in_settings', 'requirement', server_default=None)
    op.drop_column('two_step_sign_in_settings', 'required')
