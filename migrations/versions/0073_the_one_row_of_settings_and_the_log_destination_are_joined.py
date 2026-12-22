"""the wiki-wide settings in one row and the security events waiting to be sent are joined into one head

Two chains of revisions were added after 0070 apart from each other: 0071, which keeps the wiki-wide settings in the
one row of `wiki_settings`, and 0071_internal_tls with 0072 after it. This revision joins them and changes nothing in
the database; undone, it changes nothing either.

Revision ID: 0073
Revises: 0071, 0072
Create Date: 2026-12-22
"""


revision = '0073'
down_revision = ('0071', '0072')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
