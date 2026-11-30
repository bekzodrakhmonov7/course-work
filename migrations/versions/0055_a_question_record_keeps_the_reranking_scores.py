"""a question record keeps the reranking scores of the sentences given and the reranking model's name

The relevance limit replaces the closeness limit (docs/adr/0022): a question record keeps how well the sentences given
fitted the question, as the reranking model scored them, and that model's name, so that a hub administrator can judge
whether the relevance limit suits the hub. A record made before gets neither.

Undone, both are dropped.

Revision ID: 0055
Revises: 0054
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op


revision = '0055'
down_revision = '0054'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('question_records', sa.Column('reranking_scores', sa.JSON(), nullable=True))
    op.add_column('question_records', sa.Column('reranking_model', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('question_records', 'reranking_model')
    op.drop_column('question_records', 'reranking_scores')
