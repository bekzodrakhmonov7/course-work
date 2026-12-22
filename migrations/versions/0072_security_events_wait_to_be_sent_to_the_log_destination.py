"""security events wait to be sent to the log destination: a row per event not yet sent (V16.4.3, docs/adr/0032)

`unsent_security_events` holds the number of every security event the worker has yet to send to the log destination.
The row is written with its event, in the same transaction, by the accounts that record events, which may only add
one; the worker reads the rows and the events they name and removes a row once the destination has taken its event.
The events themselves stay as they are: no right on `security_events` changes but the worker's rule to read them, and
the triggers that keep them append-only are not touched (docs/adr/0018). The row names its event by number without a
foreign key, so that a TRUNCATE of the events still meets their trigger and nothing else.

Every event recorded before waits too, so an installation that names a log destination sends its whole history.

Undone, the table and the worker's rule to read the events go; the events stay.

Revision ID: 0072
Revises: 0071_internal_tls
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0072'
down_revision = '0071_internal_tls'
branch_labels = None
depends_on = None

TABLE = 'unsent_security_events'
# The accounts that record security events (0051).
RECORDING = ('wiki_api', 'wiki_upkeep', 'wiki_worker')


def _policy(role: str, command: str, rule: str) -> str:
    return f"CREATE POLICY {TABLE}_{role}_{command.lower()} ON {TABLE} AS PERMISSIVE FOR {command} TO {role} {rule}"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column('event_id', sa.BigInteger(), autoincrement=False, nullable=False),
        sa.PrimaryKeyConstraint('event_id'),
    )
    op.execute(f"INSERT INTO {TABLE} (event_id) SELECT id FROM security_events")
    op.execute(f"GRANT INSERT ON {TABLE} TO {', '.join(RECORDING)}")
    for role in RECORDING:
        op.execute(_policy(role, 'INSERT', 'WITH CHECK (true)'))
    op.execute(f"GRANT SELECT, DELETE ON {TABLE} TO wiki_worker")
    op.execute(_policy('wiki_worker', 'SELECT', 'USING (true)'))
    op.execute(_policy('wiki_worker', 'DELETE', 'USING (true)'))
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    # The worker was granted SELECT on the events in 0051 with no rule that let it see one; it now reads them to send
    # them.
    op.execute(
        "CREATE POLICY security_events_wiki_worker_select ON security_events AS PERMISSIVE FOR SELECT TO wiki_worker"
        " USING (true)"
    )


def downgrade() -> None:
    op.execute("DROP POLICY security_events_wiki_worker_select ON security_events")
    op.drop_table(TABLE)
