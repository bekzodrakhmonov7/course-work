"""every table is under row-level security, and each account of the wiki has only the rights its part needs
(SR-04, SR-09, SR-13, docs/adr/0021)

The accounts themselves (`wiki_api`, `wiki_worker`, `wiki_expirer`, the role `wiki_upkeep`) belong to the cluster and
are made by `python -m course_work.database_accounts` before this runs; it refuses while one is missing. Run as the
owner of the tables, which no rule binds (row-level security is enabled, not forced).

- `wiki_api` sees the content of the hubs the asker (`wiki.asker`, set per transaction) is a member of, only the
  current passages of their pages that are not deleted in hubs not archived, only the asker's own chat sessions and AI
  notice acknowledgments, and of the question records those Table 2 grants: every one to a hub administrator, those
  that ended "not found" to an editor. It adds question records and security events but never changes or removes one.
  Accounts, sign-in and the wiki-wide settings carry no hub, and it reads and writes them for anyone: signing in
  happens before anyone is known.
- `wiki_upkeep`, which `wiki_api` may switch to (`course_work.database.upkeep`), reads the structure of every hub and
  writes indexing work, hubs and expired pages.
- `wiki_worker` reads and writes what indexing needs in every hub.
- `wiki_expirer` reads and removes question records whose time is up, and AI notice acknowledgments.

Undone, the rules, the functions and the grants go; the accounts stay, as other databases of the cluster may use them.

Revision ID: 0051
Revises: 0050
Create Date: 2026-11-23
"""

import sqlalchemy as sa
from alembic import op


revision = '0051'
down_revision = '0050'
branch_labels = None
depends_on = None

ROLES = ('wiki_api', 'wiki_worker', 'wiki_expirer', 'wiki_upkeep')

TABLES = (
    'users', 'invitations', 'password_resets', 'link_lifetimes', 'failed_sign_ins', 'unlock_links', 'authenticators',
    'recovery_codes', 'sign_in_sessions', 'remembered_browsers', 'two_step_sign_in_settings', 'hubs',
    'switched_off_providers', 'hub_memberships', 'period_of_restoring', 'deletions', 'pages', 'page_versions',
    'indexing_work', 'attachments', 'attachment_versions', 'page_chunks', 'chat_sessions', 'chat_messages',
    'question_records', 'question_records_period', 'ai_notice_acknowledgments', 'security_events',
)

FUNCTIONS = (
    # Whom the transaction acts for; NULL when it says nobody. An unset setting reads '' once a transaction of the same
    # connection has set it.
    """CREATE FUNCTION wiki_asker() RETURNS uuid LANGUAGE sql STABLE AS $$
    SELECT NULLIF(current_setting('wiki.asker', true), '')::uuid
$$""",
    # Both run as the owner with the tables' schema first and pg_temp last: a temporary table of the caller's named
    # users or hub_memberships is never read in place of the real one.
    # The asker's role in a hub, NULL for no membership. Run as the owner, who passes by the rules: the rules of
    # hub_memberships call it, and a rule may not read its own table through itself.
    """CREATE FUNCTION wiki_hub_role(hub uuid) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = {schema}, pg_temp AS $$
    SELECT m.role::text FROM hub_memberships m WHERE m.hub_id = hub AND m.user_id = wiki_asker()
$$""",
    """CREATE FUNCTION wiki_asker_is_system_administrator() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path = {schema}, pg_temp AS $$
    SELECT EXISTS (SELECT 1 FROM users u WHERE u.id = wiki_asker() AND u.role::text <> 'user' AND u.is_active)
$$""",
)

# Accounts, sign-in and the wiki-wide settings: no hub, and the API uses them before anyone is known.
WIKI_WIDE = (
    'users', 'invitations', 'password_resets', 'link_lifetimes', 'failed_sign_ins', 'unlock_links', 'authenticators',
    'recovery_codes', 'sign_in_sessions', 'remembered_browsers', 'two_step_sign_in_settings', 'switched_off_providers',
    'period_of_restoring', 'question_records_period',
)

GRANTS = (
    *(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO wiki_api" for table in WIKI_WIDE if table != 'users'),
    "GRANT SELECT, INSERT, UPDATE ON users TO wiki_api",
    "GRANT SELECT, INSERT, UPDATE ON hubs TO wiki_api",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON hub_memberships, deletions, pages, page_versions, attachments, "
    "attachment_versions, chat_sessions, chat_messages TO wiki_api",
    "GRANT SELECT, INSERT, UPDATE ON indexing_work TO wiki_api",
    "GRANT SELECT ON page_chunks TO wiki_api",
    "GRANT SELECT, INSERT ON question_records, ai_notice_acknowledgments, security_events TO wiki_api",
    "GRANT USAGE ON SEQUENCE security_events_id_seq TO wiki_api, wiki_worker, wiki_upkeep",
    "GRANT EXECUTE ON FUNCTION wiki_asker(), wiki_hub_role(uuid), wiki_asker_is_system_administrator() "
    "TO wiki_api, wiki_upkeep, wiki_worker, wiki_expirer",

    "GRANT SELECT ON users, hub_memberships, switched_off_providers, period_of_restoring, attachment_versions "
    "TO wiki_upkeep",
    "GRANT SELECT, UPDATE ON hubs TO wiki_upkeep",
    "GRANT UPDATE (parent_id, updated_at), DELETE ON pages TO wiki_upkeep",
    "GRANT SELECT, DELETE ON deletions TO wiki_upkeep",
    "GRANT SELECT, INSERT, UPDATE ON indexing_work TO wiki_upkeep",
    "GRANT SELECT, INSERT ON security_events TO wiki_upkeep",

    "GRANT SELECT ON switched_off_providers TO wiki_worker",
    "GRANT SELECT, UPDATE ON hubs, pages, page_versions, attachments, attachment_versions, indexing_work TO wiki_worker",
    "GRANT SELECT, INSERT, DELETE ON page_chunks TO wiki_worker",
    "GRANT SELECT, INSERT ON security_events TO wiki_worker",

    "GRANT SELECT, DELETE ON ai_notice_acknowledgments TO wiki_expirer",
    "GRANT SELECT (id, asker_id, asked_at, kept_until), DELETE ON question_records TO wiki_expirer",
)

# What upkeep never reads, though it reads the rest of these tables: the text of pages, versions and file names, and
# what a question record holds of the question, the passages and the answer (docs/adr/0021).
UPKEEP_NEVER_READS = {
    'pages': ('title', 'content'),
    'page_versions': ('title', 'content'),
    'attachments': ('filename', 'folded_name'),
    'question_records': ('question', 'found', 'answer', 'named', 'invented'),
}

MEMBER = "wiki_hub_role(hub_id) IS NOT NULL"
ADMINISTERS = "wiki_hub_role(hub_id) = 'admin'"
SYSTEM_ADMINISTRATOR = "wiki_asker_is_system_administrator()"
PAGE_SEEN = "EXISTS (SELECT 1 FROM pages p WHERE p.id = page_id)"
ATTACHMENT_SEEN = "EXISTS (SELECT 1 FROM attachments a WHERE a.id = attachment_id)"
# Changing a hub's content is an editor's or a hub administrator's (Table 2): a viewer only reads.
EDITS = "wiki_hub_role(hub_id) IN ('admin', 'editor')"
PAGE_EDITED = "EXISTS (SELECT 1 FROM pages p WHERE p.id = page_id AND wiki_hub_role(p.hub_id) IN ('admin', 'editor'))"
ATTACHMENT_EDITED = (
    "EXISTS (SELECT 1 FROM attachments a JOIN pages p ON p.id = a.page_id"
    " WHERE a.id = attachment_id AND wiki_hub_role(p.hub_id) IN ('admin', 'editor'))"
)


def _policy(table: str, name: str, role: str, command: str, using: str | None = None, check: str | None = None) -> str:
    statement = f"CREATE POLICY {name} ON {table} AS PERMISSIVE FOR {command} TO {role}"
    if using is not None:
        statement += f" USING ({using})"
    if check is not None:
        statement += f" WITH CHECK ({check})"
    return statement


def _everything(table: str, role: str, rule: str) -> str:
    return _policy(table, f"{table}_{role}", role, "ALL", rule, rule)


def _content(table: str, seen: str, edited: str) -> tuple[str, ...]:
    """The API's rules of a table of a hub's content: read by its members, changed by its editors."""
    return (
        _policy(table, f"{table}_wiki_api_select", 'wiki_api', 'SELECT', seen),
        _policy(table, f"{table}_wiki_api_insert", 'wiki_api', 'INSERT', check=edited),
        _policy(table, f"{table}_wiki_api_update", 'wiki_api', 'UPDATE', edited, edited),
        _policy(table, f"{table}_wiki_api_delete", 'wiki_api', 'DELETE', edited),
    )


POLICIES = (
    *(_everything(table, 'wiki_api', 'true') for table in WIKI_WIDE),
    *(_policy(table, f"{table}_wiki_upkeep", 'wiki_upkeep', 'SELECT', 'true')
      for table in ('users', 'switched_off_providers', 'period_of_restoring')),
    _policy('switched_off_providers', 'switched_off_providers_wiki_worker', 'wiki_worker', 'SELECT', 'true'),

    # A hub's name and description are the directory's (ADR-0008): the API reads every hub, and tells "no such hub"
    # from "not a member". A system administrator makes hubs; one of them or a member changes one.
    _policy('hubs', 'hubs_wiki_api_select', 'wiki_api', 'SELECT', 'true'),
    _policy('hubs', 'hubs_wiki_api_insert', 'wiki_api', 'INSERT', check=SYSTEM_ADMINISTRATOR),
    _policy('hubs', 'hubs_wiki_api_update', 'wiki_api', 'UPDATE',
            f"{SYSTEM_ADMINISTRATOR} OR wiki_hub_role(id) IS NOT NULL",
            f"{SYSTEM_ADMINISTRATOR} OR wiki_hub_role(id) IS NOT NULL"),
    _everything('hubs', 'wiki_upkeep', 'true'),
    _everything('hubs', 'wiki_worker', 'true'),

    # A member sees the hub's members, anyone their own memberships, a system administrator whether a hub has an
    # active hub administrator. A hub administrator or a system administrator (naming the first) gives roles; anyone
    # may leave.
    _policy('hub_memberships', 'hub_memberships_wiki_api_select', 'wiki_api', 'SELECT',
            f"user_id = wiki_asker() OR {MEMBER} OR {SYSTEM_ADMINISTRATOR}"),
    _policy('hub_memberships', 'hub_memberships_wiki_api_insert', 'wiki_api', 'INSERT',
            check=f"{ADMINISTERS} OR {SYSTEM_ADMINISTRATOR}"),
    _policy('hub_memberships', 'hub_memberships_wiki_api_update', 'wiki_api', 'UPDATE',
            f"{ADMINISTERS} OR {SYSTEM_ADMINISTRATOR}", f"{ADMINISTERS} OR {SYSTEM_ADMINISTRATOR}"),
    _policy('hub_memberships', 'hub_memberships_wiki_api_delete', 'wiki_api', 'DELETE',
            f"user_id = wiki_asker() OR {ADMINISTERS} OR {SYSTEM_ADMINISTRATOR}"),
    _policy('hub_memberships', 'hub_memberships_wiki_upkeep', 'wiki_upkeep', 'SELECT', 'true'),

    # The content of a hub: read by its members, changed by its editors. A version, an attachment and its versions go
    # with their page.
    *_content('pages', MEMBER, EDITS),
    *_content('deletions', MEMBER, EDITS),
    *_content('page_versions', PAGE_SEEN, PAGE_EDITED),
    *_content('attachments', PAGE_SEEN, PAGE_EDITED),
    *_content('attachment_versions', ATTACHMENT_SEEN, ATTACHMENT_EDITED),
    _everything('indexing_work', 'wiki_api',
                "EXISTS (SELECT 1 FROM page_versions v WHERE v.id = page_version_id) "
                "OR EXISTS (SELECT 1 FROM attachment_versions v WHERE v.id = attachment_version_id)"),
    *(_everything(table, 'wiki_upkeep', 'true') for table in ('pages', 'deletions', 'indexing_work')),
    *(_policy(table, f"{table}_wiki_upkeep", 'wiki_upkeep', 'SELECT', 'true')
      for table in ('page_versions', 'attachments', 'attachment_versions')),
    *(_everything(table, 'wiki_worker', 'true')
      for table in ('pages', 'page_versions', 'attachments', 'attachment_versions', 'indexing_work', 'page_chunks')),

    # A passage: of a hub the asker is a member of and that is not archived, of a page not deleted, and of the current
    # version of the page or of its attachment. The search asks the same; this holds when it does not.
    _policy('page_chunks', 'page_chunks_wiki_api', 'wiki_api', 'SELECT',
            f"{MEMBER}"
            " AND EXISTS (SELECT 1 FROM hubs h WHERE h.id = hub_id AND h.archived_at IS NULL)"
            " AND EXISTS (SELECT 1 FROM pages p WHERE p.id = page_id AND p.deletion_id IS NULL)"
            " AND (EXISTS (SELECT 1 FROM pages p WHERE p.current_version_id = page_version_id)"
            " OR EXISTS (SELECT 1 FROM attachments a WHERE a.current_version_id = attachment_version_id))"),

    # Chat sessions are their asker's own, begun in a hub of theirs; the asker keeps them while not a member, and the
    # application hides them.
    _policy('chat_sessions', 'chat_sessions_wiki_api_select', 'wiki_api', 'SELECT', "user_id = wiki_asker()"),
    _policy('chat_sessions', 'chat_sessions_wiki_api_insert', 'wiki_api', 'INSERT',
            check=f"user_id = wiki_asker() AND {MEMBER}"),
    _policy('chat_sessions', 'chat_sessions_wiki_api_update', 'wiki_api', 'UPDATE',
            "user_id = wiki_asker()", "user_id = wiki_asker()"),
    _policy('chat_sessions', 'chat_sessions_wiki_api_delete', 'wiki_api', 'DELETE', "user_id = wiki_asker()"),
    _everything('chat_messages', 'wiki_api', "EXISTS (SELECT 1 FROM chat_sessions s WHERE s.id = session_id)"),
    _everything('ai_notice_acknowledgments', 'wiki_api', "user_id = wiki_asker()"),

    # Question records (Table 2): a hub administrator reads the hub's, an editor those of the gap report. Each is
    # added by its asker's own question, in a hub they are a member of or that of their own chat session it was asked
    # in (a stopped answer is kept after its asker left; a failed one after its session was deleted), and never changed
    # or removed but by the expirer, once its time is up.
    _policy('question_records', 'question_records_wiki_api_select', 'wiki_api', 'SELECT',
            f"{ADMINISTERS} OR (wiki_hub_role(hub_id) = 'editor' AND \"end\" = 'not_found')"),
    _policy('question_records', 'question_records_wiki_api_insert', 'wiki_api', 'INSERT',
            check=f"asker_id = wiki_asker() AND ({MEMBER} OR EXISTS (SELECT 1 FROM chat_sessions s"
                  " WHERE s.id = session_id AND s.hub_id = question_records.hub_id))"),
    _policy('question_records', 'question_records_wiki_upkeep', 'wiki_upkeep', 'SELECT', 'true'),
    _policy('question_records', 'question_records_wiki_expirer_select', 'wiki_expirer', 'SELECT', 'true'),
    _policy('question_records', 'question_records_wiki_expirer_delete', 'wiki_expirer', 'DELETE', 'kept_until <= now()'),
    _everything('ai_notice_acknowledgments', 'wiki_expirer', 'true'),

    # Security events: read by a system administrator; added by every part, with no one known before signing in.
    _policy('security_events', 'security_events_wiki_api_select', 'wiki_api', 'SELECT', SYSTEM_ADMINISTRATOR),
    *(_policy('security_events', f"security_events_{role}_insert", role, 'INSERT', check='true')
      for role in ('wiki_api', 'wiki_upkeep', 'wiki_worker')),
)


def upgrade() -> None:
    missing = [
        role
        for role in ROLES
        if not op.get_bind().execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}).first()
    ]
    if missing:
        raise RuntimeError(
            f"The database accounts {', '.join(missing)} are missing; make them first: "
            "uv run python -m course_work.database_accounts"
        )
    schema = op.get_bind().execute(sa.text("SELECT quote_ident(current_schema())")).scalar()
    for statement in FUNCTIONS:
        op.execute(statement.replace("{schema}", schema))
    for statement in (*GRANTS, *POLICIES):
        op.execute(statement)
    for table, never in UPKEEP_NEVER_READS.items():
        columns = op.get_bind().execute(
            sa.text(
                "SELECT quote_ident(column_name) FROM information_schema.columns"
                " WHERE table_schema = current_schema() AND table_name = :table AND column_name <> ALL(:never)"
                " ORDER BY ordinal_position"
            ),
            {"table": table, "never": list(never)},
        ).scalars().all()
        op.execute(f"GRANT SELECT ({', '.join(columns)}) ON {table} TO wiki_upkeep")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    # A table with deferred foreign-key checks still pending in this transaction cannot be altered.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        for (name,) in op.get_bind().execute(
            sa.text("SELECT policyname FROM pg_policies WHERE schemaname = current_schema() AND tablename = :table"),
            {"table": table},
        ).all():
            op.execute(f"DROP POLICY {name} ON {table}")
        op.execute(f"REVOKE ALL ON {table} FROM {', '.join(ROLES)}")
    op.execute(f"REVOKE ALL ON SEQUENCE security_events_id_seq FROM {', '.join(ROLES)}")
    op.execute("DROP FUNCTION wiki_asker_is_system_administrator()")
    op.execute("DROP FUNCTION wiki_hub_role(uuid)")
    op.execute("DROP FUNCTION wiki_asker()")
