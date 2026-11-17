"""two global roles: every superadmin becomes a system administrator

System administrators are peers, so the stored type offers
only `user` and `admin`. Downgrading brings the third value back but cannot
know who used to hold it.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-17
"""

from alembic import op


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def _replace_global_role(values: str, using: str) -> None:
    # Postgres cannot remove a value from an enum type, so the type is replaced.
    # The default is cast to the old type and has to step aside meanwhile.
    op.execute('ALTER TABLE users ALTER COLUMN role DROP DEFAULT')
    op.execute('ALTER TYPE global_role RENAME TO global_role_old')
    op.execute(f'CREATE TYPE global_role AS ENUM ({values})')
    op.execute(f'ALTER TABLE users ALTER COLUMN role TYPE global_role USING ({using})::global_role')
    op.execute("ALTER TABLE users ALTER COLUMN role SET DEFAULT 'user'")
    op.execute('DROP TYPE global_role_old')


def upgrade() -> None:
    _replace_global_role("'user', 'admin'", "CASE WHEN role = 'superadmin' THEN 'admin' ELSE role::text END")


def downgrade() -> None:
    _replace_global_role("'user', 'admin', 'superadmin'", 'role::text')
