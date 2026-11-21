"""a hub's embedding model is stored by name: every hub names its embedding model

A hub's model policy and embedding model are set when it is created and never
changed afterwards (docs/adr/0017), so a hub that named no embedding model, and
followed the installation's default, names the default in force now, read from
the installation's configuration of providers. Every hub keeps its policy.

Undone, a hub that names the installation's default names none again.

Revision ID: 0037
Revises: 0036
Create Date: 2026-11-21
"""

import sqlalchemy as sa
from alembic import op

from course_work.services.ai.providers import default, installation_providers


revision = '0037'
down_revision = '0036'
branch_labels = None
depends_on = None


def _default_embedding_model() -> dict[str, str]:
    provider, model = default(installation_providers(), 'embedding')
    return {'provider': provider.name, 'model': model.name}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "UPDATE hubs SET embedding_provider = :provider, embedding_model = :model "
            "WHERE embedding_model IS NULL"
        ),
        _default_embedding_model(),
    )


def downgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "UPDATE hubs SET embedding_provider = NULL, embedding_model = NULL "
            "WHERE embedding_provider = :provider AND embedding_model = :model"
        ),
        _default_embedding_model(),
    )
