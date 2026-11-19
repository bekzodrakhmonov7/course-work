"""words of existing passages: a passage written before word search gets its words from its text

No embedding is made again and no hub goes under maintenance. Undone, every
passage holds no words again, as after 0018; passages and their vectors are
left as they are.

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-19
"""

import re
import unicodedata

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None

_BATCH = 500

_page_chunks = sa.table(
    'page_chunks',
    sa.column('id', sa.Uuid()),
    sa.column('content', sa.Text()),
    sa.column('words', postgresql.ARRAY(sa.Text())),
)

_WORD = re.compile(r"[^\W_]+")


def _words(text: str) -> list[str]:
    """A copy of `words` in course_work/services/search_index/_words.py as it is at this revision.

    Copied, not imported, so this migration keeps working whatever later becomes of
    the application code; a later change to the rule brings its own migration.
    """
    kept = []
    latin_base = False
    for char in unicodedata.normalize("NFD", text.lower()):
        if unicodedata.combining(char):
            if not latin_base:
                kept.append(char)
            continue
        latin_base = unicodedata.name(char, "").startswith("LATIN")
        kept.append(char)
    plain = unicodedata.normalize("NFC", "".join(kept))
    return list(dict.fromkeys(_WORD.findall(plain)))


def upgrade() -> None:
    connection = op.get_bind()
    set_words = (
        sa.update(_page_chunks)
        .where(_page_chunks.c.id == sa.bindparam('passage_id'))
        .values(words=sa.bindparam('passage_words'))
    )
    last_id = None
    while True:
        batch = sa.select(_page_chunks.c.id, _page_chunks.c.content).order_by(_page_chunks.c.id).limit(_BATCH)
        if last_id is not None:
            batch = batch.where(_page_chunks.c.id > last_id)
        rows = connection.execute(batch).all()
        if not rows:
            return
        connection.execute(set_words, [{'passage_id': id, 'passage_words': _words(content)} for id, content in rows])
        last_id = rows[-1].id


def downgrade() -> None:
    op.execute("UPDATE page_chunks SET words = '{}'")
