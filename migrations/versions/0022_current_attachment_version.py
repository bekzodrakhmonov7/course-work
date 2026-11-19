"""current attachment version: an attachment version becomes current when its indexing is done

An attachment may have no current version until its first version is indexed,
a version records whether it has been current, and indexing work may be for an
attachment version as well as for a page version.

The newest version of every attachment becomes its current version, and every
existing version is marked as having been current: until now every reader saw
each of them. Every existing version of a searchable type is given work that is
done: it was indexed by the background task that did this until now.

Undone, the work of attachment versions is forgotten, an attachment with no
current version takes its newest, and versions forget whether they were current.

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None

# The searchable attachment types when this migration was written (course_work/services/attachments/_types.py).
_SEARCHABLE = (
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'text/plain',
    'text/markdown',
    'text/csv',
    'application/json',
    'application/x-yaml',
)


def upgrade() -> None:
    # Pointers changed earlier in this transaction are checked now, so that the table can be altered;
    # deferred again at the end.
    op.execute("SET CONSTRAINTS fk_attachments_current_version_id IMMEDIATE")
    op.alter_column('attachments', 'current_version_id', existing_type=sa.Uuid(), nullable=True)
    op.add_column(
        'attachment_versions',
        sa.Column('has_been_current', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    )
    op.alter_column('indexing_work', 'page_version_id', existing_type=sa.Uuid(), nullable=True)
    op.add_column('indexing_work', sa.Column('attachment_version_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'indexing_work_attachment_version_id_fkey', 'indexing_work', 'attachment_versions',
        ['attachment_version_id'], ['id'], ondelete='CASCADE',
    )
    op.create_index(op.f('ix_indexing_work_attachment_version_id'), 'indexing_work', ['attachment_version_id'])
    op.create_check_constraint(
        'ck_indexing_work_one_version', 'indexing_work', '(page_version_id IS NULL) <> (attachment_version_id IS NULL)'
    )

    op.execute(
        "UPDATE attachments SET current_version_id = ("
        "SELECT v.id FROM attachment_versions v WHERE v.attachment_id = attachments.id "
        "ORDER BY v.version_number DESC LIMIT 1)"
    )
    op.execute("UPDATE attachment_versions SET has_been_current = true")
    op.execute(
        sa.text(
            "INSERT INTO indexing_work (id, attachment_version_id, state, attempts, due_at) "
            "SELECT gen_random_uuid(), id, 'done', 1, created_at FROM attachment_versions "
            "WHERE content_type IN :searchable"
        ).bindparams(sa.bindparam('searchable', _SEARCHABLE, expanding=True))
    )
    op.execute("SET CONSTRAINTS fk_attachments_current_version_id DEFERRED")


def downgrade() -> None:
    # As in `upgrade`.
    op.execute("SET CONSTRAINTS fk_attachments_current_version_id IMMEDIATE")
    op.execute("DELETE FROM indexing_work WHERE attachment_version_id IS NOT NULL")
    op.drop_constraint('ck_indexing_work_one_version', 'indexing_work', type_='check')
    op.drop_index(op.f('ix_indexing_work_attachment_version_id'), table_name='indexing_work')
    op.drop_constraint('indexing_work_attachment_version_id_fkey', 'indexing_work', type_='foreignkey')
    op.drop_column('indexing_work', 'attachment_version_id')
    op.alter_column('indexing_work', 'page_version_id', existing_type=sa.Uuid(), nullable=False)
    op.drop_column('attachment_versions', 'has_been_current')
    op.execute(
        "UPDATE attachments SET current_version_id = ("
        "SELECT v.id FROM attachment_versions v WHERE v.attachment_id = attachments.id "
        "ORDER BY v.version_number DESC LIMIT 1) WHERE current_version_id IS NULL"
    )
    op.alter_column('attachments', 'current_version_id', existing_type=sa.Uuid(), nullable=False)
    op.execute("SET CONSTRAINTS fk_attachments_current_version_id DEFERRED")
