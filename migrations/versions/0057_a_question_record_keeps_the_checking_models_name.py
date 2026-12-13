"""a question record keeps the checking model's name

A sentence of an answer that passes the number rule is checked by the checking model (docs/adr/0023, step 3): a
question record keeps that model's name, so that a hub administrator sees which model removed a sentence. A record made
before gets none.

Undone, it is dropped.

Revision ID: 0057
Revises: 0056
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op


revision = '0057'
down_revision = '0056'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('question_records', sa.Column('checking_model', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('question_records', 'checking_model')
