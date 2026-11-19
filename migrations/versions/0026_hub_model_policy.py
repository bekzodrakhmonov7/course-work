"""hub model policy: a hub has a model policy and its answering, embedding and scan's models

Every hub becomes "local only". Each model is a registered provider's name and
the model's name there; an empty answering or embedding model is the
installation's default and an empty scan's model the answering model, so every
existing hub has the installation's defaults.

Revision ID: 0026
Revises: 0025
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None

_MODELS = ('answering', 'embedding', 'scan')


def upgrade() -> None:
    postgresql.ENUM('local_only', 'any_configured_provider', name='model_policy').create(op.get_bind())
    op.add_column(
        'hubs',
        sa.Column(
            'model_policy',
            postgresql.ENUM('local_only', 'any_configured_provider', name='model_policy', create_type=False),
            server_default='local_only',
            nullable=False,
        ),
    )
    for model in _MODELS:
        op.add_column('hubs', sa.Column(f'{model}_provider', sa.String(length=200), nullable=True))
        op.add_column('hubs', sa.Column(f'{model}_model', sa.String(length=200), nullable=True))


def downgrade() -> None:
    for model in _MODELS:
        op.drop_column('hubs', f'{model}_model')
        op.drop_column('hubs', f'{model}_provider')
    op.drop_column('hubs', 'model_policy')
    postgresql.ENUM(name='model_policy').drop(op.get_bind())
