"""question records are kept 365 days by default: the period in force until a system administrator sets one

The period not set is now 365 days instead of 180; it lives in the code (`KEPT_DAYS`), not in a row. Nothing here
changes a row: a record made before keeps its time, and a period a system administrator set stays. The AI notice
names the new period, so whoever acknowledged 180 days acknowledges again.

Undone, nothing changes either.

Revision ID: 0040
Revises: 0039
Create Date: 2026-11-22
"""


revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
