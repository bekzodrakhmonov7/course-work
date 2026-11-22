"""versions are never changed: the database keeps a page version and an attachment version as saved, whatever the role

Triggers on `page_versions` and `attachment_versions` (docs/adr/0019): an UPDATE raises unless it changes only
`is_latest`, `has_been_current` from false to true, or `created_by_id` to NULL; a DELETE raises unless the version's
page or attachment is already gone; a TRUNCATE always raises. The model installs the same statements when the tests
build the tables (`models.VERSIONS_ARE_NEVER_CHANGED`); a test compares this copy with it. A later migration that must
change versions disables them in plain sight.

Undone, the triggers and their function are dropped.

Revision ID: 0047
Revises: 0046
Create Date: 2026-11-22
"""

from alembic import op

revision = '0047'
down_revision = '0046'
branch_labels = None
depends_on = None

VERSIONS_ARE_NEVER_CHANGED = (
    """CREATE FUNCTION versions_are_never_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF (to_jsonb(NEW) - 'is_latest' - 'has_been_current' - 'created_by_id')
                = (to_jsonb(OLD) - 'is_latest' - 'has_been_current' - 'created_by_id')
            AND (NEW.has_been_current OR NOT OLD.has_been_current)
            AND (NEW.created_by_id IS NOT DISTINCT FROM OLD.created_by_id OR NEW.created_by_id IS NULL) THEN
            RETURN NEW;
        END IF;
    ELSIF TG_OP = 'DELETE' THEN
        IF TG_TABLE_NAME = 'page_versions' THEN
            IF NOT EXISTS (SELECT FROM pages WHERE id = OLD.page_id) THEN
                RETURN OLD;
            END IF;
        ELSIF NOT EXISTS (SELECT FROM attachments WHERE id = OLD.attachment_id) THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ': versions are never changed, ' || TG_OP || ' refused';
END
$$""",
    "CREATE TRIGGER page_versions_are_never_changed BEFORE UPDATE OR DELETE ON page_versions "
    "FOR EACH ROW EXECUTE FUNCTION versions_are_never_changed()",
    "CREATE TRIGGER page_versions_are_never_truncated BEFORE TRUNCATE ON page_versions "
    "FOR EACH STATEMENT EXECUTE FUNCTION versions_are_never_changed()",
    "CREATE TRIGGER attachment_versions_are_never_changed BEFORE UPDATE OR DELETE ON attachment_versions "
    "FOR EACH ROW EXECUTE FUNCTION versions_are_never_changed()",
    "CREATE TRIGGER attachment_versions_are_never_truncated BEFORE TRUNCATE ON attachment_versions "
    "FOR EACH STATEMENT EXECUTE FUNCTION versions_are_never_changed()",
)


def upgrade() -> None:
    for statement in VERSIONS_ARE_NEVER_CHANGED:
        op.execute(statement)


def downgrade() -> None:
    for table in ("attachment_versions", "page_versions"):
        op.execute(f"DROP TRIGGER {table}_are_never_truncated ON {table}")
        op.execute(f"DROP TRIGGER {table}_are_never_changed ON {table}")
    op.execute("DROP FUNCTION versions_are_never_changed()")
