"""attachment versions: every attachment is kept as numbered versions, and points at its current one

Every existing attachment becomes an attachment with version 1, which is
current: the version takes its type, size, bytes, uploader and time, and keeps
the storage path it has, so no bytes move. Its passages are pointed at that
version. Version 1 is given the attachment's own id.

An attachment's name, trimmed and folded to one letter case, is unique on its
page. Where a page already holds several attachments whose names are equal
that way, all are kept: the oldest keeps its name and each later one gets the
first number before its extension that is free on the page, `report (2).pdf`.
Their attachment references still resolve: they name the attachment, not its name.

Undone, an attachment holds the type, size and bytes of its current version
again; its other versions are forgotten, and their bytes are left in storage.
Numbered names stay as they are.

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None

_LONGEST_NAME = 255


def _folded(name: str) -> str:
    return name.strip().casefold()


def _numbered(name: str, number: int) -> str:
    stem, dot, extension = name.rpartition(".")
    if not stem:
        stem, dot, extension = name, "", ""
    suffix = f" ({number})"
    stem = stem[: max(0, _LONGEST_NAME - len(suffix) - len(dot) - len(extension))]
    return f"{stem}{suffix}{dot}{extension}"


def _names_unique_per_page(connection) -> list[dict]:
    """The name and folded name of every attachment, numbered where its page holds an older one of an equal name."""
    rows = connection.execute(
        sa.text("SELECT id, page_id, filename FROM attachments ORDER BY page_id, created_at, id")
    ).all()
    keepers: dict = {}
    later = []
    for attachment_id, page_id, filename in rows:
        names = keepers.setdefault(page_id, {})
        if _folded(filename) in names:
            later.append((attachment_id, page_id, filename))
        else:
            names[_folded(filename)] = (attachment_id, filename)
    taken = {page_id: set(names) for page_id, names in keepers.items()}
    named = [
        {"id": attachment_id, "filename": filename, "folded_name": folded_name}
        for names in keepers.values()
        for folded_name, (attachment_id, filename) in names.items()
    ]
    for attachment_id, page_id, filename in later:
        number = 2
        while _folded(_numbered(filename, number)) in taken[page_id]:
            number += 1
        filename = _numbered(filename, number)
        taken[page_id].add(_folded(filename))
        named.append({"id": attachment_id, "filename": filename, "folded_name": _folded(filename)})
    return named


def upgrade() -> None:
    op.create_table(
        'attachment_versions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('attachment_id', sa.Uuid(), nullable=False),
        sa.Column('version_number', sa.Integer(), nullable=False),
        sa.Column('content_type', sa.String(length=100), nullable=False),
        sa.Column('file_size', sa.Integer(), nullable=False),
        sa.Column('storage_path', sa.String(length=500), nullable=False),
        sa.Column('created_by_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['attachment_id'], ['attachments.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('attachment_id', 'version_number', name='uq_attachment_versions_attachment_number'),
    )
    op.create_index(op.f('ix_attachment_versions_attachment_id'), 'attachment_versions', ['attachment_id'])
    op.create_index(op.f('ix_attachment_versions_created_by_id'), 'attachment_versions', ['created_by_id'])
    op.execute(
        "INSERT INTO attachment_versions "
        "(id, attachment_id, version_number, content_type, file_size, storage_path, created_by_id, created_at) "
        "SELECT id, id, 1, content_type, file_size, storage_path, created_by_id, created_at FROM attachments"
    )

    op.add_column('attachments', sa.Column('folded_name', sa.Text(), nullable=True))
    op.add_column('attachments', sa.Column('current_version_id', sa.Uuid(), nullable=True))
    connection = op.get_bind()
    named = _names_unique_per_page(connection)
    if named:
        connection.execute(
            sa.text("UPDATE attachments SET filename = :filename, folded_name = :folded_name WHERE id = :id"),
            named,
        )
    op.execute("UPDATE attachments SET current_version_id = id")
    op.alter_column('attachments', 'folded_name', nullable=False)
    op.alter_column('attachments', 'current_version_id', nullable=False)
    op.create_unique_constraint('uq_attachments_page_folded_name', 'attachments', ['page_id', 'folded_name'])
    op.create_foreign_key(
        'fk_attachments_current_version_id', 'attachments', 'attachment_versions',
        ['current_version_id'], ['id'], deferrable=True, initially='DEFERRED',
    )
    op.drop_column('attachments', 'content_type')
    op.drop_column('attachments', 'file_size')
    op.drop_column('attachments', 'storage_path')

    op.add_column('page_chunks', sa.Column('attachment_version_id', sa.Uuid(), nullable=True))
    op.execute("UPDATE page_chunks SET attachment_version_id = attachment_id WHERE attachment_id IS NOT NULL")
    op.create_foreign_key(
        'page_chunks_attachment_version_id_fkey', 'page_chunks', 'attachment_versions',
        ['attachment_version_id'], ['id'], ondelete='CASCADE',
    )
    op.create_index(op.f('ix_page_chunks_attachment_version_id'), 'page_chunks', ['attachment_version_id'])


def downgrade() -> None:
    # The pointer to the current version is checked at commit; checked at once instead, the
    # updates below leave no pending check in the way of altering the table.
    op.execute("SET CONSTRAINTS fk_attachments_current_version_id IMMEDIATE")
    op.drop_index(op.f('ix_page_chunks_attachment_version_id'), table_name='page_chunks')
    op.drop_constraint('page_chunks_attachment_version_id_fkey', 'page_chunks', type_='foreignkey')
    op.drop_column('page_chunks', 'attachment_version_id')

    op.add_column('attachments', sa.Column('content_type', sa.String(length=100), nullable=True))
    op.add_column('attachments', sa.Column('file_size', sa.Integer(), nullable=True))
    op.add_column('attachments', sa.Column('storage_path', sa.String(length=500), nullable=True))
    op.execute(
        "UPDATE attachments SET content_type = v.content_type, file_size = v.file_size, storage_path = v.storage_path "
        "FROM attachment_versions v WHERE v.id = attachments.current_version_id"
    )
    op.alter_column('attachments', 'content_type', nullable=False)
    op.alter_column('attachments', 'file_size', nullable=False)
    op.alter_column('attachments', 'storage_path', nullable=False)
    op.drop_constraint('fk_attachments_current_version_id', 'attachments', type_='foreignkey')
    op.drop_constraint('uq_attachments_page_folded_name', 'attachments', type_='unique')
    op.drop_column('attachments', 'current_version_id')
    op.drop_column('attachments', 'folded_name')

    op.drop_index(op.f('ix_attachment_versions_created_by_id'), table_name='attachment_versions')
    op.drop_index(op.f('ix_attachment_versions_attachment_id'), table_name='attachment_versions')
    op.drop_table('attachment_versions')
