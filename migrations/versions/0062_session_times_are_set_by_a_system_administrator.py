"""session times are set by a system administrator: the table session_times

How long a session lasts idle and at most was read from `WIKI_SESSION_IDLE_MINUTES` and `WIKI_SESSION_LIFETIME_HOURS`;
one row of `session_times` now holds what a system administrator set, and none means 30 minutes and 12 hours. Only
the api reads it.

Undone, the table is dropped.

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op


revision = '0062'
down_revision = '0061'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'session_times',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('idle_minutes', sa.Integer(), nullable=False),
        sa.Column('lifetime_hours', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON session_times TO wiki_api")
    op.execute(
        "CREATE POLICY session_times_wiki_api ON session_times AS PERMISSIVE FOR ALL TO wiki_api "
        "USING (true) WITH CHECK (true)"
    )
    op.execute("ALTER TABLE session_times ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table('session_times')
