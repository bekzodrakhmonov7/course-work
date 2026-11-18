"""moving an authenticator: the secret of the new device waits beside the one in use

While a user moves their authenticator to another device, the device they have
keeps working. The new secret, encrypted, is kept in `pending_secret_encrypted`
until a first code from the new device is accepted, and then replaces `secret_encrypted`.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('authenticators', sa.Column('pending_secret_encrypted', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('authenticators', 'pending_secret_encrypted')
