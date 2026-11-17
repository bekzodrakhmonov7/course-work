"""invitations: an email address is offered a place among the users

An invitation is its own record, because no user exists until it is accepted.
Only a hash of the emailed link's token is stored, and the database itself
allows at most one pending invitation per address.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-17
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'invitations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=False),
        # The users' type, which exists already.
        sa.Column(
            'role',
            postgresql.ENUM('user', 'admin', name='global_role', create_type=False),
            server_default='user',
            nullable=False,
        ),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('invited_by_id', sa.Uuid(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            'status',
            sa.Enum('pending', 'accepted', 'revoked', name='invitation_status'),
            server_default='pending',
            nullable=False,
        ),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['invited_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index(
        'uq_invitations_pending_email',
        'invitations',
        ['email'],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index('uq_invitations_pending_email', table_name='invitations')
    op.drop_table('invitations')
    # Dropping the table leaves its own enum type behind; global_role stays with the users.
    op.execute('DROP TYPE invitation_status')
