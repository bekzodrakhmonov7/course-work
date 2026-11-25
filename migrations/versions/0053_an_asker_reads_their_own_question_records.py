"""an asker reads the question records of their own questions, for the export of their personal data (NFR-11,
docs/adr/0021)

Until now the API's rule let only a hub's administrators (and its editors, those that ended "not found") read its
question records. A person exporting the data the wiki holds about them gets the records of the questions they asked,
whatever their hub role, in hubs they have left included. Nobody else's records are opened to them.

Undone, the rule goes.

Revision ID: 0053
Revises: 0052
Create Date: 2026-11-25
"""

from alembic import op


revision = '0053'
down_revision = '0052'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE POLICY question_records_wiki_api_select_own ON question_records AS PERMISSIVE FOR SELECT TO wiki_api"
        " USING (asker_id = wiki_asker())"
    )


def downgrade() -> None:
    op.execute("DROP POLICY question_records_wiki_api_select_own ON question_records")
