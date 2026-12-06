"""the operator changes the data keys, and a security event may be the operator's (ADR-0026)

A security event names the operator as who acted, on the server rather than as a user: it carries no user. One made
before is not. When the api starts it records "data key added" for a newest data key newer than any recorded; the
number of the newest recorded is read by a function of the owner's, since the api's account reads the security events
only for a system administrator.

Undone, both are dropped.

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op


revision = '0060'
down_revision = '0059'
branch_labels = None
depends_on = None

NEWEST_RECORDED_DATA_KEY = """CREATE FUNCTION wiki_newest_recorded_data_key() RETURNS integer LANGUAGE sql STABLE
SECURITY DEFINER SET search_path = {schema}, pg_temp AS $$
    SELECT max((e.details ->> 'key_number')::integer) FROM security_events e WHERE e.event_type = 'data_key_added'
$$"""


def upgrade() -> None:
    op.add_column(
        'security_events', sa.Column('by_operator', sa.Boolean(), server_default=sa.text('false'), nullable=False)
    )
    schema = op.get_bind().execute(sa.text("SELECT quote_ident(current_schema())")).scalar()
    op.execute(NEWEST_RECORDED_DATA_KEY.replace("{schema}", schema))
    op.execute("REVOKE ALL ON FUNCTION wiki_newest_recorded_data_key() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION wiki_newest_recorded_data_key() TO wiki_api")


def downgrade() -> None:
    op.execute("DROP FUNCTION wiki_newest_recorded_data_key()")
    op.drop_column('security_events', 'by_operator')
