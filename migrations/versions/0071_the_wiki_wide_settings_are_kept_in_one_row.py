"""the wiki-wide settings are kept in one row: the table wiki_settings, and switched_off_providers goes

Fourteen tables of one row each held a group of wiki-wide settings. Their columns now sit in the one row of
`wiki_settings`, a group's columns all empty until a system administrator sets it; what was set is carried over. A
remembering switched off, an empty `remembered_browser_days` before, is kept as 0 days, since an empty column now
means "never set". The mail password stays encrypted as it was: it is bound to its group's name, which is the name of
its table before.

Each account reads only what it read before: the api the whole row; the worker the indexing and assistant settings;
upkeep the period of restoring.

`switched_off_providers` has been read only by the first-start import of the providers file since the registry moved
into the database (0061), which carried it over to `providers.switched_on`. It goes too; the migration refuses while
it names a provider and nothing was imported yet, as that would lose it: start the wiki once on 0070 first.

Undone, the fourteen tables come back with what was set, and `switched_off_providers` comes back empty.

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op


revision = '0071'
down_revision = '0070'
branch_labels = None
depends_on = None

# The server defaults the tables had before.
OLD_SERVER_DEFAULTS = {'required': 'false', 'remembered_browser_days': '7', 'neighbours_each_side': '2'}
STRING = {'mail_host': 253, 'mail_tls': 16, 'mail_username': 254, 'mail_password': 1000, 'mail_sender': 320}

# Each table of a group: its columns, each as (column before, column of wiki_settings, nullable before).
GROUPS = {
    'link_lifetimes': (
        ('invitation_hours', 'invitation_hours', False),
        ('reset_link_hours', 'reset_link_hours', False),
    ),
    'session_times': (
        ('idle_minutes', 'session_idle_minutes', False),
        ('lifetime_hours', 'session_lifetime_hours', False),
    ),
    'attachment_limits': (
        ('largest_attachment_mb', 'largest_attachment_mb', False),
        ('largest_unpacked_attachment_mb', 'largest_unpacked_attachment_mb', False),
    ),
    'indexing_settings': tuple(
        (name, name, False)
        for name in ('delay_notice_minutes', 'most_waiting_versions', 'passage_size_tokens', 'passage_overlap_tokens')
    ),
    'assistant_settings': tuple(
        (name, name, False)
        for name in (
            'chat_exchanges_sent', 'sentences_given', 'neighbours_each_side', 'prompt_max_tokens', 'question_max_chars',
            'answer_first_token_wait_seconds', 'answer_between_tokens_wait_seconds',
        )
    ),
    'usage_limits': tuple(
        (name, name, False) for name in ('questions_per_minute', 'user_daily_tokens', 'hub_daily_tokens')
    ),
    'lockout_settings': tuple(
        (name, name, False)
        for name in ('failed_sign_ins', 'window_minutes', 'lockout_minutes', 'unlock_links_per_lockout')
    ),
    'password_rule_settings': (('shortest', 'password_shortest', False), ('longest', 'password_longest', False)),
    'request_limit': (('per_minute', 'requests_per_minute', False),),
    'link_interval': (('minutes', 'link_interval_minutes', False),),
    'mail_settings': (
        ('host', 'mail_host', False),
        ('port', 'mail_port', False),
        ('tls', 'mail_tls', False),
        ('username', 'mail_username', True),
        ('password', 'mail_password', True),
        ('timeout_seconds', 'mail_timeout_seconds', False),
        ('sender', 'mail_sender', False),
    ),
    'two_step_sign_in_settings': (
        ('required', 'two_step_required', False),
        ('remembered_browser_days', 'remembered_browser_days', True),
    ),
    'period_of_restoring': (('days', 'restoring_days', False),),
    'question_records_period': (('days', 'question_records_days', False),),
}

# Created before row-level security (0051): the api may also remove their row.
BEFORE_0051 = ('link_lifetimes', 'two_step_sign_in_settings', 'period_of_restoring', 'question_records_period')
# Read by the worker (0063, 0064) and by upkeep (0051).
WORKER_READS = ('indexing_settings', 'assistant_settings')
UPKEEP_READS = ('period_of_restoring',)


def _type(column: str) -> sa.types.TypeEngine:
    if column == 'two_step_required':
        return sa.Boolean()
    if column == 'mail_tls':
        return sa.Enum('none', 'starttls', 'tls', name='mailtls', native_enum=False, length=16)
    if column in STRING:
        return sa.String(length=STRING[column])
    return sa.Integer()


def _old_type(table: str, column: str) -> sa.types.TypeEngine:
    if table == 'mail_settings' and column == 'tls':
        return sa.Enum('none', 'starttls', 'tls', name='mailtls', native_enum=False, length=16)
    if table == 'mail_settings' and column in ('host', 'username', 'password', 'sender'):
        return sa.String(length=STRING[f'mail_{column}'])
    if column == 'required':
        return sa.Boolean()
    return sa.Integer()


def _columns(table: str) -> tuple[str, ...]:
    return tuple(new for _, new, _ in GROUPS[table])


def upgrade() -> None:
    connection = op.get_bind()
    if connection.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM switched_off_providers) AND NOT EXISTS (SELECT 1 FROM providers)")
    ):
        raise RuntimeError(
            "switched_off_providers names a provider and the providers file was never imported: start the wiki once "
            "on revision 0070, so that the import carries it over, then migrate again."
        )

    op.create_table(
        'wiki_settings',
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        *(sa.Column(new, _type(new), nullable=True) for table in GROUPS for _, new, _ in GROUPS[table]),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint('id = 1', name='ck_wiki_settings_one_row'),
    )
    op.execute("INSERT INTO wiki_settings (id) VALUES (1)")
    for table, columns in GROUPS.items():
        values = ", ".join(
            f"{new} = COALESCE(t.{old}, 0)" if new == 'remembered_browser_days' else f"{new} = t.{old}"
            for old, new, _ in columns
        )
        op.execute(f"UPDATE wiki_settings SET {values} FROM {table} t WHERE wiki_settings.id = 1 AND t.id = 1")

    op.execute("GRANT SELECT, INSERT, UPDATE ON wiki_settings TO wiki_api")
    op.execute(
        "CREATE POLICY wiki_settings_wiki_api ON wiki_settings AS PERMISSIVE FOR ALL TO wiki_api USING (true) "
        "WITH CHECK (true)"
    )
    worker = ", ".join(('id', *(column for table in WORKER_READS for column in _columns(table))))
    op.execute(f"GRANT SELECT ({worker}) ON wiki_settings TO wiki_worker")
    op.execute(
        "CREATE POLICY wiki_settings_wiki_worker ON wiki_settings AS PERMISSIVE FOR SELECT TO wiki_worker USING (true)"
    )
    upkeep = ", ".join(('id', *(column for table in UPKEEP_READS for column in _columns(table))))
    op.execute(f"GRANT SELECT ({upkeep}) ON wiki_settings TO wiki_upkeep")
    op.execute(
        "CREATE POLICY wiki_settings_wiki_upkeep ON wiki_settings AS PERMISSIVE FOR SELECT TO wiki_upkeep USING (true)"
    )
    op.execute("ALTER TABLE wiki_settings ENABLE ROW LEVEL SECURITY")

    for table in (*GROUPS, 'switched_off_providers'):
        op.drop_table(table)


def downgrade() -> None:
    op.create_table(
        'switched_off_providers',
        sa.Column('provider', sa.String(length=200), primary_key=True),
        sa.Column('switched_off_by_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('switched_off_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON switched_off_providers TO wiki_api")
    op.execute("GRANT SELECT ON switched_off_providers TO wiki_upkeep, wiki_worker")
    for role, command in (('wiki_api', 'ALL'), ('wiki_upkeep', 'SELECT'), ('wiki_worker', 'SELECT')):
        check = " WITH CHECK (true)" if command == 'ALL' else ""
        op.execute(
            f"CREATE POLICY switched_off_providers_{role} ON switched_off_providers AS PERMISSIVE FOR {command} "
            f"TO {role} USING (true){check}"
        )
    op.execute("ALTER TABLE switched_off_providers ENABLE ROW LEVEL SECURITY")

    for table, columns in GROUPS.items():
        op.create_table(
            table,
            sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
            *(
                sa.Column(
                    old,
                    _old_type(table, old),
                    nullable=nullable,
                    server_default=OLD_SERVER_DEFAULTS.get(old),
                )
                for old, _, nullable in columns
            ),
            sa.PrimaryKeyConstraint('id'),
        )
        selected = ", ".join(
            "CASE remembered_browser_days WHEN 0 THEN NULL ELSE COALESCE(remembered_browser_days, 7) END"
            if new == 'remembered_browser_days'
            else "COALESCE(two_step_required, false)"
            if new == 'two_step_required'
            else new
            for _, new, _ in columns
        )
        set_ = " OR ".join(f"{new} IS NOT NULL" for _, new, _ in columns)
        op.execute(
            f"INSERT INTO {table} (id, {', '.join(old for old, _, _ in columns)}) "
            f"SELECT 1, {selected} FROM wiki_settings WHERE id = 1 AND ({set_})"
        )
        rights = "SELECT, INSERT, UPDATE, DELETE" if table in BEFORE_0051 else "SELECT, INSERT, UPDATE"
        op.execute(f"GRANT {rights} ON {table} TO wiki_api")
        op.execute(
            f"CREATE POLICY {table}_wiki_api ON {table} AS PERMISSIVE FOR ALL TO wiki_api USING (true) "
            "WITH CHECK (true)"
        )
        for role, tables in (('wiki_worker', WORKER_READS), ('wiki_upkeep', UPKEEP_READS)):
            if table in tables:
                op.execute(f"GRANT SELECT ON {table} TO {role}")
                op.execute(
                    f"CREATE POLICY {table}_{role} ON {table} AS PERMISSIVE FOR SELECT TO {role} USING (true)"
                )
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    op.drop_table('wiki_settings')
