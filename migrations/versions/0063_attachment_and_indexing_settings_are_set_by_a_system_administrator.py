"""attachment and indexing settings are set by a system administrator: the tables attachment_limits and
indexing_settings

The largest attachment, the largest an Office file may unpack to, the minutes after which a delayed version is noticed,
how many versions of a hub may wait to be indexed, and the passage size and overlap were settings of the installation.
One row of each table now holds what a system administrator set, and none means the former defaults still hold. The api
reads and sets both; the worker reads the indexing settings for the passage size and overlap.

Undone, both tables are dropped.

Revision ID: 0063
Revises: 0062
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op


revision = '0063'
down_revision = '0062'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'attachment_limits',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('largest_attachment_mb', sa.Integer(), nullable=False),
        sa.Column('largest_unpacked_attachment_mb', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'indexing_settings',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('delay_notice_minutes', sa.Integer(), nullable=False),
        sa.Column('most_waiting_versions', sa.Integer(), nullable=False),
        sa.Column('passage_size_tokens', sa.Integer(), nullable=False),
        sa.Column('passage_overlap_tokens', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    for table in ('attachment_limits', 'indexing_settings'):
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO wiki_api")
        op.execute(
            f"CREATE POLICY {table}_wiki_api ON {table} AS PERMISSIVE FOR ALL TO wiki_api USING (true) WITH CHECK (true)"
        )
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT ON indexing_settings TO wiki_worker")
    op.execute(
        "CREATE POLICY indexing_settings_wiki_worker ON indexing_settings AS PERMISSIVE FOR SELECT TO wiki_worker "
        "USING (true)"
    )


def downgrade() -> None:
    op.drop_table('indexing_settings')
    op.drop_table('attachment_limits')
