"""the scan uses the answering model: a hub's scan's model is dropped

Every hub's content scan is made by its answering model from now on. The marks
of a replaced scan's model go with it.

Undone, the scan's model comes back empty, which is the answering model, and the
marks dropped do not come back.

Revision ID: 0035
Revises: 0034
Create Date: 2026-11-21
"""

import sqlalchemy as sa
from alembic import op


revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column('hubs', 'scan_model')
    op.drop_column('hubs', 'scan_provider')
    op.execute(
        "UPDATE hubs SET replaced_models = coalesce("
        "(SELECT jsonb_agg(mark) FROM jsonb_array_elements(replaced_models) AS mark WHERE mark->>'use' <> 'scan'),"
        " '[]'::jsonb) WHERE replaced_models @> '[{\"use\": \"scan\"}]'"
    )


def downgrade() -> None:
    op.add_column('hubs', sa.Column('scan_provider', sa.String(length=200), nullable=True))
    op.add_column('hubs', sa.Column('scan_model', sa.String(length=200), nullable=True))
