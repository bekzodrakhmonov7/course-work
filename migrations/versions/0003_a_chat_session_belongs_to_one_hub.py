"""a chat session belongs to one hub

The hub becomes mandatory, so the foreign key can no longer empty it when the
hub goes: the session goes with its hub instead, like the hub's pages. A
session started outside a hub can be reached by no request any more and is
removed. Downgrading allows such sessions again but cannot bring them back.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-17
"""

from alembic import op


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def _hub_foreign_key(ondelete: str) -> None:
    op.drop_constraint('chat_sessions_hub_id_fkey', 'chat_sessions', type_='foreignkey')
    op.create_foreign_key(
        'chat_sessions_hub_id_fkey', 'chat_sessions', 'hubs', ['hub_id'], ['id'], ondelete=ondelete
    )


def upgrade() -> None:
    op.execute('DELETE FROM chat_sessions WHERE hub_id IS NULL')
    op.alter_column('chat_sessions', 'hub_id', nullable=False)
    _hub_foreign_key('CASCADE')


def downgrade() -> None:
    _hub_foreign_key('SET NULL')
    op.alter_column('chat_sessions', 'hub_id', nullable=True)
