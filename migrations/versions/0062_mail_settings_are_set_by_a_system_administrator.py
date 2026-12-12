"""mail settings are set by a system administrator: the table mail_settings

The mail server the wiki sends through was named in the environment, the password in a secret file. One row of
`mail_settings` now holds what a system administrator set, the password encrypted with the data keys; none means
today's values still hold. Only the api reads it.

Undone, the table is dropped, and with it what was set.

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
        'mail_settings',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('host', sa.String(length=253), nullable=False),
        sa.Column('port', sa.Integer(), nullable=False),
        sa.Column('tls', sa.Enum('none', 'starttls', 'tls', name='mailtls', native_enum=False, length=16), nullable=False),
        sa.Column('username', sa.String(length=254), nullable=True),
        sa.Column('password', sa.String(length=1000), nullable=True),
        sa.Column('timeout_seconds', sa.Integer(), nullable=False),
        sa.Column('sender', sa.String(length=320), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON mail_settings TO wiki_api")
    op.execute(
        "CREATE POLICY mail_settings_wiki_api ON mail_settings AS PERMISSIVE FOR ALL TO wiki_api USING (true) "
        "WITH CHECK (true)"
    )
    op.execute("ALTER TABLE mail_settings ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table('mail_settings')
