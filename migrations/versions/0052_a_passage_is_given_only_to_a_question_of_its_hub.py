"""a passage is given only to a question asked in its hub: the rule of the passages knows the chat session the
question is asked in, not only who asks (SR-04, docs/adr/0021)

Until now the API's rule admitted the current passages of every hub the asker is a member of. A member of two hubs,
asking in one, was kept from the other's passages only by the search's own filter. The search now also tells the
database the asker's chat session the question is asked in (`wiki.chat_session`). The rule admits only passages of
that chat session's hub, and only when the chat session is the asker's own. A search that names no chat session finds
no passage. A chat session's hub is never changed by the API (it may change only the title), and a passage counts as
its hub's only while its page is in that hub.

Undone, the rule of 0051 is back.

Revision ID: 0052
Revises: 0051
Create Date: 2026-11-23
"""

from alembic import op


revision = '0052'
down_revision = '0051'
branch_labels = None
depends_on = None

# 0051's rule, as it is undone to.
IN_VIEW_0051 = (
    "wiki_hub_role(hub_id) IS NOT NULL"
    " AND EXISTS (SELECT 1 FROM hubs h WHERE h.id = hub_id AND h.archived_at IS NULL)"
    " AND EXISTS (SELECT 1 FROM pages p WHERE p.id = page_id AND p.deletion_id IS NULL)"
    " AND (EXISTS (SELECT 1 FROM pages p WHERE p.current_version_id = page_version_id)"
    " OR EXISTS (SELECT 1 FROM attachments a WHERE a.current_version_id = attachment_version_id))"
)

IN_VIEW = (
    "wiki_hub_role(hub_id) IS NOT NULL"
    " AND EXISTS (SELECT 1 FROM hubs h WHERE h.id = hub_id AND h.archived_at IS NULL)"
    " AND EXISTS (SELECT 1 FROM pages p WHERE p.id = page_id AND p.hub_id = page_chunks.hub_id AND p.deletion_id IS NULL)"
    " AND (EXISTS (SELECT 1 FROM pages p WHERE p.current_version_id = page_version_id)"
    " OR EXISTS (SELECT 1 FROM attachments a WHERE a.current_version_id = attachment_version_id))"
)

ASKED_HERE = (
    "EXISTS (SELECT 1 FROM chat_sessions s WHERE s.id = wiki_chat_session()"
    " AND s.user_id = wiki_asker() AND s.hub_id = page_chunks.hub_id)"
)


def _policy(rule: str) -> str:
    return f"CREATE POLICY page_chunks_wiki_api ON page_chunks AS PERMISSIVE FOR SELECT TO wiki_api USING ({rule})"


def upgrade() -> None:
    # The chat session the question is asked in; NULL when the transaction names none.
    op.execute(
        """CREATE FUNCTION wiki_chat_session() RETURNS uuid LANGUAGE sql STABLE AS $$
    SELECT NULLIF(current_setting('wiki.chat_session', true), '')::uuid
$$"""
    )
    op.execute("GRANT EXECUTE ON FUNCTION wiki_chat_session() TO wiki_api, wiki_upkeep, wiki_worker, wiki_expirer")
    op.execute("DROP POLICY page_chunks_wiki_api ON page_chunks")
    op.execute(_policy(f"{ASKED_HERE} AND {IN_VIEW}"))
    # The hub a question is asked in is the chat session's: the API renames a chat session, never moves it.
    op.execute("REVOKE UPDATE ON chat_sessions FROM wiki_api")
    op.execute("GRANT UPDATE (title, updated_at) ON chat_sessions TO wiki_api")


def downgrade() -> None:
    op.execute("REVOKE UPDATE ON chat_sessions FROM wiki_api")
    op.execute("GRANT UPDATE ON chat_sessions TO wiki_api")
    op.execute("DROP POLICY page_chunks_wiki_api ON page_chunks")
    op.execute(_policy(IN_VIEW_0051))
    op.execute("DROP FUNCTION wiki_chat_session()")

