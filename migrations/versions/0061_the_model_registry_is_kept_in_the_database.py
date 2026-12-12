"""the model registry is kept in the database: the tables providers and provider_models (ADR-0027)

The providers and their models were registered in `providers.toml`, read at each start. They now live in these two
tables; the api imports the file once, on the first start with an empty registry, carrying over each provider's
switched-off state from `switched_off_providers`, which nothing else reads any more. A provider's access key is kept
encrypted with the data keys. The api reads and changes the registry; the worker reads it, and upkeep reads it at
start.

Undone, both tables are dropped, and with them what was registered since.

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op


revision = '0061'
down_revision = '0060'
branch_labels = None
depends_on = None

TABLES = ('providers', 'provider_models')


def upgrade() -> None:
    op.create_table(
        'providers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=200), nullable=False, unique=True),
        sa.Column('kind', sa.String(length=40), nullable=False),
        sa.Column('address', sa.String(length=500), nullable=True),
        sa.Column('location', sa.String(length=20), nullable=False),
        sa.Column('access_key_encrypted', sa.Text(), nullable=True),
        sa.Column('switched_on', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.CheckConstraint("location IN ('on_premises', 'cloud')", name='ck_providers_location'),
    )
    op.create_table(
        'provider_models',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('provider_id', sa.Integer(), sa.ForeignKey('providers.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('purpose', sa.String(length=20), nullable=False),
        sa.Column('dimensions', sa.Integer(), nullable=True),
        sa.Column('is_default', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('score_limit', sa.Float(), nullable=True),
        sa.Column('takes_no_temperature', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('no_thinking', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.UniqueConstraint('provider_id', 'name', 'purpose', name='uq_provider_models_provider_name_purpose'),
    )
    op.create_index(
        'uq_provider_models_default_purpose', 'provider_models', ['purpose'], unique=True,
        postgresql_where=sa.text('is_default'),
    )
    for table in TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO wiki_api")
        op.execute(f"GRANT SELECT ON {table} TO wiki_worker, wiki_upkeep")
        op.execute(
            f"CREATE POLICY {table}_wiki_api ON {table} AS PERMISSIVE FOR ALL TO wiki_api USING (true) WITH CHECK (true)"
        )
        for role in ('wiki_worker', 'wiki_upkeep'):
            op.execute(f"CREATE POLICY {table}_{role} ON {table} AS PERMISSIVE FOR SELECT TO {role} USING (true)")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute("GRANT USAGE ON SEQUENCE providers_id_seq, provider_models_id_seq TO wiki_api")


def downgrade() -> None:
    op.drop_table('provider_models')
    op.drop_table('providers')
