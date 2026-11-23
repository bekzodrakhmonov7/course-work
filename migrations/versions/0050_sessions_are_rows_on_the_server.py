"""sessions are rows on the server: sign_in_sessions (docs/adr/0020)

A session is a row holding the hash of the token its browser's cookie carries, when it was opened and when it was last
used; it ends when the row goes. The tokens of the prototype were signed and kept nowhere: none of them is accepted any
more, so everyone signs in once again.

Undone, the table is dropped.

Revision ID: 0050
Revises: 0049
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op


revision = '0050'
down_revision = '0049'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'sign_in_sessions',
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('for_set_up_only', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('token_hash'),
    )
    op.create_index(op.f('ix_sign_in_sessions_user_id'), 'sign_in_sessions', ['user_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_sign_in_sessions_user_id'), table_name='sign_in_sessions')
    op.drop_table('sign_in_sessions')
