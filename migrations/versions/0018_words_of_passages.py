"""words of passages: every passage keeps its words, for word search

A passage already in the index gets no words here: it is found by meaning only
until its words are worked out from its text. Undone, the words are dropped;
passages and their vectors are left as they are.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'page_chunks',
        sa.Column('words', postgresql.ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'")),
    )
    # The default only fills the passages that exist; every passage written from now on brings its own words.
    op.alter_column('page_chunks', 'words', server_default=None)
    op.create_index('ix_page_chunks_words', 'page_chunks', ['words'], postgresql_using='gin')


def downgrade() -> None:
    op.drop_index('ix_page_chunks_words', table_name='page_chunks', postgresql_using='gin')
    op.drop_column('page_chunks', 'words')
