"""passage vectors are 1024 wide: page_chunks.embedding becomes vector(1024)

Every embedding model the wiki registers gives at most 1024 dimensions (bge-m3 gives 1024), so a passage's vector keeps
only its first 1024 numbers: the rest are the zeros it was padded with. A passage whose model gave more than 1024
dimensions would lose part of its vector, so the migration refuses while one exists; rebuild its hub with a model of at
most 1024 dimensions first.

Undone, the vectors are padded with zeros to 4096 again.

Revision ID: 0048
Revises: 0047
Create Date: 2026-11-23
"""

from alembic import op
from sqlalchemy import text


revision = '0048'
down_revision = '0047'
branch_labels = None
depends_on = None


def upgrade() -> None:
    wider = op.get_bind().execute(text('SELECT count(*) FROM page_chunks WHERE dimension > 1024')).scalar()
    if wider:
        raise RuntimeError(
            f'{wider} passages have vectors of more than 1024 dimensions; rebuild their hubs with an embedding model of '
            'at most 1024 dimensions before this migration'
        )
    op.execute('ALTER TABLE page_chunks ALTER COLUMN embedding TYPE vector(1024) USING subvector(embedding, 1, 1024)')


def downgrade() -> None:
    op.execute(
        'ALTER TABLE page_chunks ALTER COLUMN embedding TYPE vector(4096) '
        'USING CASE WHEN embedding IS NULL THEN NULL '
        'ELSE (embedding::real[] || array_fill(0::real, ARRAY[3072]))::vector(4096) END'
    )
