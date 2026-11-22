"""the model label of an answer: an answer keeps the model that wrote it and where its provider ran

Written with the answer, never changed: the provider's name, the model's name and the provider's location,
on_premises or cloud, as they were when it was written (FR-19). Answers stored before, questions and a "not
found" sentence no model was asked for have none.

Undone, the labels are dropped.

Revision ID: 0039
Revises: 0038
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op


revision = '0039'
down_revision = '0038'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chat_messages', sa.Column('model_provider', sa.String(200), nullable=True))
    op.add_column('chat_messages', sa.Column('model_name', sa.String(200), nullable=True))
    op.add_column('chat_messages', sa.Column('model_location', sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column('chat_messages', 'model_location')
    op.drop_column('chat_messages', 'model_name')
    op.drop_column('chat_messages', 'model_provider')
