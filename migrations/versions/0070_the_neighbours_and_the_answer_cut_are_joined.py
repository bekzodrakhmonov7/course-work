"""the neighbours and the answer cut are joined: one head after 0069 and 0069_answer_cut

Candidate 4's 0069 (sentences given with their neighbours) and 0069_answer_cut (a question record says whether its
answer was cut) both revise 0068 (spec "complex questions"); this revision revises both, so the migrations have one
head again. It changes nothing in the database.

Undone, nothing changes: the two revisions are heads again, each undone on its own.

Revision ID: 0070
Revises: 0069, 0069_answer_cut
Create Date: 2026-12-14
"""


revision = '0070'
down_revision = ('0069', '0069_answer_cut')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
