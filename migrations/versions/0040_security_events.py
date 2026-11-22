"""security events: kept in the database, never changed or removed

Each holds its type, its actor or the email address given, its object, its hub, its outcome, the network address and
the database's time. The table starts empty: the events written to the application log before are not copied. An
UPDATE, a DELETE or a TRUNCATE of it always raises, by triggers that hold for every role (docs/adr/0018); the model
installs the same SQL, `APPEND_ONLY`, and a test checks both are one.

Undone, the events are dropped.

Revision ID: 0040
Revises: 0039
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op


revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None

APPEND_ONLY = (
    """CREATE FUNCTION security_events_are_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING MESSAGE = 'security events are append-only: ' || TG_OP || ' refused';
END
$$""",
    """CREATE TRIGGER security_events_are_never_changed BEFORE UPDATE OR DELETE ON security_events
    FOR EACH ROW EXECUTE FUNCTION security_events_are_append_only()""",
    """CREATE TRIGGER security_events_are_never_emptied BEFORE TRUNCATE ON security_events
    FOR EACH STATEMENT EXECUTE FUNCTION security_events_are_append_only()""",
)


def upgrade() -> None:
    op.create_table(
        'security_events',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('event_type', sa.String(length=64), nullable=False),
        sa.Column('actor_id', sa.Uuid(), nullable=True),
        sa.Column('actor_email', sa.String(length=320), nullable=True),
        sa.Column('object_type', sa.String(length=32), nullable=True),
        sa.Column('object_id', sa.String(length=200), nullable=True),
        sa.Column('hub_id', sa.Uuid(), nullable=True),
        sa.Column('outcome', sa.String(length=16), nullable=False),
        sa.Column('source_address', sa.String(length=64), nullable=True),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id']),
        sa.ForeignKeyConstraint(['hub_id'], ['hubs.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_security_events_occurred_at'), 'security_events', ['occurred_at'])
    op.create_index(op.f('ix_security_events_actor_id'), 'security_events', ['actor_id'])
    op.create_index(op.f('ix_security_events_hub_id'), 'security_events', ['hub_id'])
    for statement in APPEND_ONLY:
        op.execute(statement)


def downgrade() -> None:
    op.drop_table('security_events')
    op.execute('DROP FUNCTION security_events_are_append_only()')
