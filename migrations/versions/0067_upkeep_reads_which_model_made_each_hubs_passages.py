"""upkeep reads which model made each hub's passages, never their text (ADR-0027)

A provider or model is not removed from the registry while a hub's stored passages were made by it, archived hubs
included. The api asks that as `wiki_upkeep`, which may now read, of every passage, its hub and the provider and name
of the model that made it: not its text, nor its vector.

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-12
"""

from alembic import op


revision = '0067'
down_revision = '0066'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT SELECT (hub_id, embedding_provider, embedding_model) ON page_chunks TO wiki_upkeep")
    op.execute(
        "CREATE POLICY page_chunks_wiki_upkeep ON page_chunks AS PERMISSIVE FOR SELECT TO wiki_upkeep USING (true)"
    )


def downgrade() -> None:
    op.execute("DROP POLICY page_chunks_wiki_upkeep ON page_chunks")
    op.execute("REVOKE SELECT (hub_id, embedding_provider, embedding_model) ON page_chunks FROM wiki_upkeep")
