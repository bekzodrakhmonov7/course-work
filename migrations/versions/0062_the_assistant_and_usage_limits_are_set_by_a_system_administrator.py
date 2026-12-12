"""the assistant and usage limits are set by a system administrator: the tables assistant_settings and usage_limits

What the assistant is given and waits for (exchanges sent, sentences given, prompt token budget, longest question, the
two waits for an answer) and how much it may be used (questions per minute, a person's and a hub's daily tokens) were
settings of the installation. One row of each table now holds what a system administrator set; none means the values
the installation used before still hold. The api reads and sets both; the worker reads the assistant's, for the prompt
token budget an Ollama answering model is built with.

Undone, both tables are dropped.

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op


revision = '0062'
down_revision = '0061'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'assistant_settings',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('chat_exchanges_sent', sa.Integer(), nullable=False),
        sa.Column('sentences_given', sa.Integer(), nullable=False),
        sa.Column('prompt_max_tokens', sa.Integer(), nullable=False),
        sa.Column('question_max_chars', sa.Integer(), nullable=False),
        sa.Column('answer_first_token_wait_seconds', sa.Integer(), nullable=False),
        sa.Column('answer_between_tokens_wait_seconds', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'usage_limits',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('questions_per_minute', sa.Integer(), nullable=False),
        sa.Column('user_daily_tokens', sa.Integer(), nullable=False),
        sa.Column('hub_daily_tokens', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    for table in ('assistant_settings', 'usage_limits'):
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO wiki_api")
        op.execute(
            f"CREATE POLICY {table}_wiki_api ON {table} AS PERMISSIVE FOR ALL TO wiki_api USING (true) WITH CHECK (true)"
        )
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT ON assistant_settings TO wiki_worker")
    op.execute(
        "CREATE POLICY assistant_settings_wiki_worker ON assistant_settings AS PERMISSIVE FOR SELECT TO wiki_worker "
        "USING (true)"
    )


def downgrade() -> None:
    op.drop_table('usage_limits')
    op.drop_table('assistant_settings')
