"""lockout, password rule, request limit and link interval are set by a system administrator: four tables of one row

The lockout (five failed sign-ins in 15 minutes, 15 minutes long, three unlock links), the password lengths (12 to
128), the requests one network address may send a minute (100) and the shortest time between two emailed links (one
minute) were constants of the code. One row of each table now holds what a system administrator set, and none means
those still hold. Only the api reads and changes them.

Undone, the four tables are dropped, and with them what was set.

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

TABLES = {
    'lockout_settings': ('failed_sign_ins', 'window_minutes', 'lockout_minutes', 'unlock_links_per_lockout'),
    'password_rule_settings': ('shortest', 'longest'),
    'request_limit': ('per_minute',),
    'link_interval': ('minutes',),
}


def upgrade() -> None:
    for table, columns in TABLES.items():
        op.create_table(
            table,
            sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
            *(sa.Column(column, sa.Integer(), nullable=False) for column in columns),
            sa.PrimaryKeyConstraint('id'),
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO wiki_api")
        op.execute(
            f"CREATE POLICY {table}_wiki_api ON {table} AS PERMISSIVE FOR ALL TO wiki_api USING (true) WITH CHECK (true)"
        )
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
