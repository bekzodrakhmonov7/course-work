"""answers are remembered

The first question of a chat session that ended answered is remembered: the same first question in the same hub,
asked while the documentation it was answered from is unchanged, gets the identical answer at once, replayed without
the answering or checking model. An entry holds a digest of its key, never the question nor its asker, and is kept as
long as the question record it was made with. The API reads and adds a hub's entries for its members; the expirer
removes them once their time has passed. A question record says whether its answer came from memory; one made before
did not.

Undone, both are dropped.

Revision ID: 0058
Revises: 0057
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op


revision = '0058'
down_revision = '0057'
branch_labels = None
depends_on = None

MEMBER = "wiki_hub_role(hub_id) IS NOT NULL"


def upgrade() -> None:
    op.add_column(
        'question_records', sa.Column('from_memory', sa.Boolean(), server_default='false', nullable=False)
    )
    op.create_table(
        'answer_memory',
        sa.Column('key', sa.String(length=64), nullable=False),
        sa.Column('hub_id', sa.Uuid(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('parts', sa.JSON(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('named', sa.JSON(), nullable=False),
        sa.Column('invented', sa.JSON(), nullable=False),
        sa.Column('quotes', sa.JSON(), nullable=False),
        sa.Column('removed', sa.JSON(), nullable=False),
        sa.Column('kept_until', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['hub_id'], ['hubs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('key'),
    )
    op.create_index(op.f('ix_answer_memory_hub_id'), 'answer_memory', ['hub_id'], unique=False)
    op.create_index(op.f('ix_answer_memory_kept_until'), 'answer_memory', ['kept_until'], unique=False)
    op.execute("GRANT SELECT, INSERT ON answer_memory TO wiki_api")
    op.execute("GRANT SELECT, DELETE ON answer_memory TO wiki_expirer")
    op.execute(
        f"CREATE POLICY answer_memory_wiki_api_select ON answer_memory AS PERMISSIVE FOR SELECT TO wiki_api"
        f" USING ({MEMBER})"
    )
    op.execute(
        f"CREATE POLICY answer_memory_wiki_api_insert ON answer_memory AS PERMISSIVE FOR INSERT TO wiki_api"
        f" WITH CHECK ({MEMBER})"
    )
    op.execute(
        "CREATE POLICY answer_memory_wiki_expirer_select ON answer_memory AS PERMISSIVE FOR SELECT TO wiki_expirer"
        " USING (true)"
    )
    op.execute(
        "CREATE POLICY answer_memory_wiki_expirer_delete ON answer_memory AS PERMISSIVE FOR DELETE TO wiki_expirer"
        " USING (kept_until <= now())"
    )
    op.execute("ALTER TABLE answer_memory ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f('ix_answer_memory_kept_until'), table_name='answer_memory')
    op.drop_index(op.f('ix_answer_memory_hub_id'), table_name='answer_memory')
    op.drop_table('answer_memory')
    op.drop_column('question_records', 'from_memory')
