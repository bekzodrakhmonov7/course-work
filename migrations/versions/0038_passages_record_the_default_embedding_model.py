"""passages record the default embedding model: no hub goes under maintenance

A hub's embedding model is never changed (docs/adr/0017), so nothing is rebuilt by
another model any more. Passages made before passages recorded their model were
made by the installation's default embedding model, read from the installation's
configuration of providers, and now say so; rebuild work still waiting is
removed, and nothing is rebuilt.

Undone, nothing changes: the passages keep the model they record, and the
rebuild work removed does not come back.

Revision ID: 0038
Revises: 0037
Create Date: 2026-11-21
"""

import sqlalchemy as sa
from alembic import op

from course_work.services.ai.providers import default, installation_providers


revision = '0038'
down_revision = '0037'
branch_labels = None
depends_on = None


def upgrade() -> None:
    provider, model = default(installation_providers(), 'embedding')
    run = op.get_bind().execute
    run(
        sa.text(
            "UPDATE page_chunks SET embedding_provider = :provider, embedding_model = :model "
            "WHERE embedding_model IS NULL"
        ),
        {'provider': provider.name, 'model': model.name},
    )
    run(sa.text("DELETE FROM indexing_work WHERE rebuild AND state IN ('queued', 'indexing')"))


def downgrade() -> None:
    pass
