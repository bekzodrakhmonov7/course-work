"""question records hold every field of FR-20: the chat session, the prompt's version, the provider, three times, tokens

A record names the chat session it was asked in (no foreign key: it stays after the session is deleted), the version
of the prompt's wording, the provider of the model and where it runs, how long the search took, the time until the
first words, and the tokens in and out as the provider reported them. `took_ms` is `total_ms`. A record made before
gets none of the new fields; nothing else in it changes.

Undone, the new fields are dropped and `total_ms` is `took_ms` again.

Revision ID: 0042
Revises: 0041
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op


revision = '0042'
down_revision = '0041'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column('question_records', 'took_ms', new_column_name='total_ms')
    op.add_column('question_records', sa.Column('session_id', sa.Uuid(), nullable=True))
    op.add_column('question_records', sa.Column('provider', sa.String(200), nullable=True))
    op.add_column('question_records', sa.Column('location', sa.String(16), nullable=True))
    op.add_column('question_records', sa.Column('prompt_version', sa.Integer(), nullable=True))
    op.add_column('question_records', sa.Column('search_ms', sa.Integer(), nullable=True))
    op.add_column('question_records', sa.Column('first_words_ms', sa.Integer(), nullable=True))
    op.add_column('question_records', sa.Column('tokens_in', sa.Integer(), nullable=True))
    op.add_column('question_records', sa.Column('tokens_out', sa.Integer(), nullable=True))


def downgrade() -> None:
    for column in (
        'tokens_out', 'tokens_in', 'first_words_ms', 'search_ms', 'prompt_version', 'location', 'provider', 'session_id'
    ):
        op.drop_column('question_records', column)
    op.alter_column('question_records', 'total_ms', new_column_name='took_ms')
