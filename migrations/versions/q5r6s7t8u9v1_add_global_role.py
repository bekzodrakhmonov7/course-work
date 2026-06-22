"""add_global_role

Revision ID: q5r6s7t8u9v1
Revises: p4q5r6s7t8u9
Create Date: 2026-06-21

Replace the boolean is_superuser column on users with a three-tier
GlobalRole enum (user / admin / superadmin).

Backfill rules:
  - is_superuser=true  -> 'superadmin'  (first registered user, Supabase admin claims)
  - is_superuser=false -> 'user'

Admin and superadmin share the same permissions; the only difference is
that superadmin is protected from demotion/disabling, and only superadmin
can change another user's role.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "q5r6s7t8u9v1"
down_revision = "p4q5r6s7t8u9"
branch_labels = None
depends_on = None

global_role = postgresql.ENUM("user", "admin", "superadmin", name="global_role", create_type=False)


def upgrade() -> None:
    bind = op.get_bind()

    if bind.dialect.name == "postgresql":
        global_role.create(bind, checkfirst=True)
        op.add_column("users", sa.Column("role", global_role, nullable=True))
        op.execute("UPDATE users SET role = CASE WHEN is_superuser THEN 'superadmin'::global_role ELSE 'user'::global_role END")
        op.alter_column("users", "role", nullable=False, server_default="user")
        op.drop_column("users", "is_superuser")
    else:
        # SQLite (tests): enum stored as VARCHAR
        op.add_column("users", sa.Column("role", sa.String(length=20), nullable=True, server_default="user"))
        op.execute("UPDATE users SET role = CASE WHEN is_superuser THEN 'superadmin' ELSE 'user' END")
        op.alter_column("users", "role", nullable=False, server_default="user")
        op.drop_column("users", "is_superuser")


def downgrade() -> None:
    bind = op.get_bind()
    op.add_column(
        "users",
        sa.Column("is_superuser", sa.Boolean(), server_default="false", nullable=False),
    )
    op.execute("UPDATE users SET is_superuser = (role IN ('admin', 'superadmin'))")
    op.drop_column("users", "role")
    if bind.dialect.name == "postgresql":
        global_role.drop(bind, checkfirst=True)
