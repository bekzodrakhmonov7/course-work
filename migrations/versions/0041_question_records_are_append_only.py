"""question records are append-only: the database refuses to change one, whatever the role

Triggers on `question_records` (ADR-0018): an UPDATE or TRUNCATE always raises, and a DELETE raises unless the row's
`kept_until` has passed by the database's clock. They fire for the superuser and the table owner too. The model
installs the same statements when the tests build the tables (`models.QUESTION_RECORDS_ARE_APPEND_ONLY`); a later
migration that must change records disables them in plain sight.

Undone, the triggers and their function are dropped.

Revision ID: 0041
Revises: 0040
Create Date: 2026-11-22
"""

from alembic import op

revision = '0041'
down_revision = '0040'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE FUNCTION question_records_are_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.kept_until <= now() THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION USING MESSAGE = 'question records are append-only, ' || TG_OP || ' refused (ADR-0018)';
END
$$"""
    )
    op.execute(
        "CREATE TRIGGER question_records_are_append_only BEFORE UPDATE OR DELETE ON question_records "
        "FOR EACH ROW EXECUTE FUNCTION question_records_are_append_only()"
    )
    op.execute(
        "CREATE TRIGGER question_records_are_never_truncated BEFORE TRUNCATE ON question_records "
        "FOR EACH STATEMENT EXECUTE FUNCTION question_records_are_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER question_records_are_never_truncated ON question_records")
    op.execute("DROP TRIGGER question_records_are_append_only ON question_records")
    op.execute("DROP FUNCTION question_records_are_append_only()")
