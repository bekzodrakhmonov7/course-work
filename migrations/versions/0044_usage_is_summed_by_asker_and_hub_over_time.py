"""usage is summed by asker and by hub over time: question records are indexed by (asker_id, asked_at) and by
(hub_id, asked_at)

The usage of a period and the daily limits sum a person's or a hub's records of a span of time; the index on `hub_id`
alone becomes one on `hub_id` and `asked_at`, and one on `asker_id` and `asked_at` is added.

Undone, the index on `hub_id` alone is back and the one by asker is dropped.

Revision ID: 0044
Revises: 0043
Create Date: 2026-11-22
"""

from alembic import op


revision = '0044'
down_revision = '0043'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index('ix_question_records_hub_id', table_name='question_records')
    op.create_index('ix_question_records_hub_id_asked_at', 'question_records', ['hub_id', 'asked_at'])
    op.create_index('ix_question_records_asker_id_asked_at', 'question_records', ['asker_id', 'asked_at'])


def downgrade() -> None:
    op.drop_index('ix_question_records_asker_id_asked_at', table_name='question_records')
    op.drop_index('ix_question_records_hub_id_asked_at', table_name='question_records')
    op.create_index('ix_question_records_hub_id', 'question_records', ['hub_id'])
