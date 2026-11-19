"""The migrations and the models describe the same database.

The other tests build their tables straight from the models, so nothing else
would notice a model changed without a migration, or a migration that builds
something the models do not describe.
"""

from datetime import UTC, datetime

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from pgvector import Vector
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from course_work.database import Base
from course_work.models import MAX_EMBEDDING_DIM
from course_work.services.indexing import IndexingWorker
from course_work.services.search_index._vectors import pad_vector
from tests.fakes import FakeStorageService, fake_embedding, make_search_index


def _alembic(connection) -> Config:
    config = Config("alembic.ini")
    config.attributes["connection"] = connection
    return config


async def test_the_migrations_build_the_database_the_models_describe(empty_schema):
    def migrate_then_compare(connection):
        command.upgrade(_alembic(connection), "head")
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "compare_server_default": True}
        )
        return compare_metadata(context, Base.metadata)

    async with empty_schema.begin() as connection:
        differences = await connection.run_sync(migrate_then_compare)

    assert differences == []


async def test_the_migrations_can_be_undone_and_run_again(empty_schema):
    def up_down_up(connection):
        config = _alembic(connection)
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        after_downgrade = inspect(connection).get_table_names()
        command.upgrade(config, "head")
        return after_downgrade, inspect(connection).get_table_names()

    async with empty_schema.begin() as connection:
        after_downgrade, after_upgrade = await connection.run_sync(up_down_up)

    assert after_downgrade == ["alembic_version"]
    assert set(Base.metadata.tables) <= set(after_upgrade)


async def test_superadmins_become_system_administrators_and_the_stored_type_loses_the_value(empty_schema):
    def roles_and_offered(connection):
        roles = dict(connection.execute(text("SELECT email, role::text FROM users")).all())
        # Read from the catalog: a statement naming the type itself is cached and breaks once the type is replaced.
        offered = connection.execute(
            text(
                "SELECT array_agg(enumlabel::text ORDER BY enumsortorder) FROM pg_enum JOIN pg_type ON pg_type.oid = enumtypid "
                "WHERE typname = 'global_role' AND typnamespace = current_schema()::regnamespace"
            )
        ).scalar()
        return roles, offered

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0001")
        for role in ("user", "admin", "superadmin"):
            connection.execute(
                text("INSERT INTO users (id, email, password_hash, role) VALUES (gen_random_uuid(), :email, 'x', :role)"),
                {"email": f"was-{role}@example.com", "role": role},
            )
        command.upgrade(config, "head")
        connection.execute(
            text("INSERT INTO users (id, email, password_hash) VALUES (gen_random_uuid(), 'default@example.com', 'x')")
        )
        upgraded = roles_and_offered(connection)
        command.downgrade(config, "0001")
        return upgraded, roles_and_offered(connection)

    async with empty_schema.begin() as connection:
        (roles, offered), (roles_after_downgrade, offered_after_downgrade) = await connection.run_sync(migrate)

    assert roles == {
        "was-user@example.com": "user",
        "was-admin@example.com": "admin",
        "was-superadmin@example.com": "admin",
        "default@example.com": "user",
    }
    assert offered == ["user", "admin"]
    assert roles_after_downgrade == roles
    assert offered_after_downgrade == ["user", "admin", "superadmin"]


async def test_a_hub_that_existed_before_hubs_could_be_archived_is_not_archived(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0013")
        connection.execute(text("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')"))
        command.upgrade(config, "head")
        return connection.execute(text("SELECT name, archived_at, archived_by_id FROM hubs")).all()

    async with empty_schema.begin() as connection:
        hubs = await connection.run_sync(migrate)

    assert [tuple(hub) for hub in hubs] == [("Research", None, None)]


async def test_every_attachment_becomes_an_attachment_with_one_current_version_and_equal_names_on_a_page_are_numbered(
    empty_schema,
):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0016")
        run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
        run("INSERT INTO users (id, email, password_hash, full_name) VALUES (gen_random_uuid(), 'ed@example.com', 'x', 'Ed')")
        run("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')")
        for title in ("Plans", "Other"):
            run("INSERT INTO pages (id, hub_id, title) SELECT gen_random_uuid(), id, :title FROM hubs", title=title)
        attachments = [
            # page, name, uploaded at; the oldest of equal names keeps its name
            ("Plans", "report.pdf", "2026-01-01"),
            ("Plans", "REPORT.PDF", "2026-01-03"),
            ("Plans", "report (2).pdf", "2026-01-02"),
            ("Plans", "Report.pdf", "2026-01-04"),
            ("Plans", "notes", "2026-01-05"),
            ("Plans", "NOTES", "2026-01-06"),
            ("Other", "report.pdf", "2026-01-07"),
        ]
        for position, (title, name, uploaded_at) in enumerate(attachments):
            run(
                "INSERT INTO attachments (id, page_id, filename, content_type, file_size, storage_path, created_by_id, created_at) "
                "SELECT gen_random_uuid(), pages.id, :name, 'application/pdf', :size, :path, users.id, :uploaded_at "
                "FROM pages, users WHERE pages.title = :title",
                name=name, size=100 + position, path=f"hub/page/{position}", uploaded_at=datetime.fromisoformat(f"{uploaded_at}T09:00+00:00"), title=title,
            )
        run(
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, source_type, attachment_id) "
            "SELECT gen_random_uuid(), page_id, (SELECT id FROM hubs), 0, 'a passage', 'attachment', id "
            "FROM attachments WHERE storage_path = 'hub/page/0'"
        )
        ids_before = dict(run("SELECT storage_path, id FROM attachments").all())

        command.upgrade(config, "head")
        upgraded = run(
            "SELECT a.id, p.title, a.filename, a.folded_name, v.version_number, v.content_type, v.file_size, "
            "v.storage_path, u.full_name, v.created_at = a.created_at, "
            "(SELECT count(*) FROM attachment_versions WHERE attachment_id = a.id) "
            "FROM attachments a JOIN pages p ON p.id = a.page_id "
            "JOIN attachment_versions v ON v.id = a.current_version_id JOIN users u ON u.id = v.created_by_id "
            "ORDER BY v.storage_path"
        ).all()
        passages = run(
            "SELECT c.attachment_version_id = a.current_version_id FROM page_chunks c JOIN attachments a ON a.id = c.attachment_id"
        ).all()

        command.downgrade(config, "0016")
        downgraded = run("SELECT id, filename, content_type, file_size, storage_path FROM attachments ORDER BY storage_path").all()
        return ids_before, upgraded, passages, downgraded

    async with empty_schema.begin() as connection:
        ids_before, upgraded, passages, downgraded = await connection.run_sync(migrate)

    # Each kept its id, so every attachment reference still resolves, and its bytes: none moved.
    assert [(row[0], row[7]) for row in upgraded] == [(ids_before[row[7]], row[7]) for row in upgraded]
    assert [tuple(row[1:5]) + tuple(row[5:7]) + tuple(row[8:]) for row in upgraded] == [
        ("Plans", "report.pdf", "report.pdf", 1, "application/pdf", 100, "Ed", True, 1),
        ("Plans", "REPORT (3).PDF", "report (3).pdf", 1, "application/pdf", 101, "Ed", True, 1),
        ("Plans", "report (2).pdf", "report (2).pdf", 1, "application/pdf", 102, "Ed", True, 1),
        ("Plans", "Report (4).pdf", "report (4).pdf", 1, "application/pdf", 103, "Ed", True, 1),
        ("Plans", "notes", "notes", 1, "application/pdf", 104, "Ed", True, 1),
        ("Plans", "NOTES (2)", "notes (2)", 1, "application/pdf", 105, "Ed", True, 1),
        ("Other", "report.pdf", "report.pdf", 1, "application/pdf", 106, "Ed", True, 1),
    ]
    assert passages == [(True,)]
    # Undone, the attachment holds its current version's type, size and bytes again, under the name it has now.
    assert [tuple(row[1:]) for row in downgraded] == [
        (row[2], row[5], row[6], row[7]) for row in upgraded
    ]


async def test_undone_an_attachment_of_several_versions_keeps_its_current_version(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "head")
        run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
        run("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')")
        run("INSERT INTO pages (id, hub_id, title) SELECT gen_random_uuid(), id, 'Plans' FROM hubs")
        attachment_id = run(
            "INSERT INTO attachments (id, page_id, filename, folded_name, current_version_id) "
            "SELECT gen_random_uuid(), id, 'Report.pdf', 'report.pdf', gen_random_uuid() FROM pages RETURNING id"
        ).scalar()
        # Version 2 is current: the one kept is the current version, neither the first nor the newest.
        for number, size in ((1, 100), (2, 200), (3, 300)):
            version_id = run(
                "INSERT INTO attachment_versions (id, attachment_id, version_number, content_type, file_size, storage_path) "
                "VALUES (gen_random_uuid(), :attachment_id, :number, 'application/pdf', :size, :path) RETURNING id",
                attachment_id=attachment_id, number=number, size=size, path=f"hub/page/v{number}",
            ).scalar()
            if number == 2:
                run("UPDATE attachments SET current_version_id = :version_id", version_id=version_id)

        command.downgrade(config, "0016")
        downgraded = run("SELECT id, filename, file_size, storage_path FROM attachments").all()
        command.upgrade(config, "head")
        upgraded_again = run(
            "SELECT a.id, v.version_number, v.file_size, v.storage_path FROM attachments a "
            "JOIN attachment_versions v ON v.attachment_id = a.id"
        ).all()
        return attachment_id, downgraded, upgraded_again

    async with empty_schema.begin() as connection:
        attachment_id, downgraded, upgraded_again = await connection.run_sync(migrate)

    assert [tuple(row) for row in downgraded] == [(attachment_id, "Report.pdf", 200, "hub/page/v2")]
    # Brought back, it is an attachment of one version again: the one it kept.
    assert [tuple(row) for row in upgraded_again] == [(attachment_id, 1, 200, "hub/page/v2")]


async def test_every_page_version_that_existed_before_indexing_work_has_its_work_done(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0017")
        run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
        run("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')")
        run("INSERT INTO pages (id, hub_id, title) SELECT gen_random_uuid(), id, 'Plans' FROM hubs")
        for number in (1, 2):
            run(
                "INSERT INTO page_versions (id, page_id, version_number, title, is_latest) "
                "SELECT gen_random_uuid(), id, :number, 'Plans', :is_latest FROM pages",
                number=number, is_latest=number == 2,
            )

        command.upgrade(config, "head")
        return run(
            "SELECT v.version_number, w.state FROM page_versions v JOIN indexing_work w ON w.page_version_id = v.id AND NOT w.rebuild "
            "ORDER BY v.version_number"
        ).all()

    async with empty_schema.begin() as connection:
        work = await connection.run_sync(migrate)

    # Nothing waits: those versions were indexed as they were saved.
    assert [tuple(row) for row in work] == [(1, "done"), (2, "done")]


async def test_after_the_current_version_came_every_page_answers_from_its_newest_version_as_before(empty_schema):
    vector = Vector._to_db(pad_vector(await fake_embedding().aembed_query("plans text")), MAX_EMBEDDING_DIM)

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0018")
        run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
        run("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')")
        run("INSERT INTO pages (id, hub_id, title, content) SELECT gen_random_uuid(), id, 'Plans', 'plans text' FROM hubs")
        for number in (1, 2):
            run(
                "INSERT INTO page_versions (id, page_id, version_number, title, content, is_latest) "
                "SELECT gen_random_uuid(), id, :number, 'Plans', :content, :is_latest FROM pages",
                number=number, content="old text" if number == 1 else "plans text", is_latest=number == 2,
            )
        run(
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, source_type, embedding, dimension) "
            "SELECT gen_random_uuid(), id, hub_id, 0, 'plans text', 'page', CAST(:vector AS vector), 16 FROM pages",
            vector=vector,
        )

        command.upgrade(config, "head")
        current = run(
            "SELECT v.version_number FROM pages p JOIN page_versions v ON v.id = p.current_version_id"
        ).scalars().all()
        have_been_current = run("SELECT has_been_current FROM page_versions ORDER BY version_number").scalars().all()
        passages = run(
            "SELECT v.version_number FROM page_chunks c JOIN page_versions v ON v.id = c.page_version_id"
        ).scalars().all()
        hub_id = run("SELECT id FROM hubs").scalar()
        return current, have_been_current, passages, hub_id

    async with empty_schema.begin() as connection:
        current, have_been_current, passages, hub_id = await connection.run_sync(migrate)

    # The newest version answers, from the passages it had; every version was seen by every reader until now.
    assert current == [2]
    assert have_been_current == [True, True]
    assert passages == [2]
    index = make_search_index(async_sessionmaker(empty_schema, expire_on_commit=False))
    assert [passage.text for passage in await index.search("plans text", [hub_id])] == ["plans text"]


async def test_after_the_current_attachment_version_came_every_attachment_answers_from_its_newest_version(empty_schema):
    vector = Vector._to_db(pad_vector(await fake_embedding().aembed_query("report text")), MAX_EMBEDDING_DIM)

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0019")
        run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
        run("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')")
        run("INSERT INTO pages (id, hub_id, title) SELECT gen_random_uuid(), id, 'Plans' FROM hubs")
        for name, content_type in (("report.pdf", "application/pdf"), ("chart.png", "image/png")):
            attachment_id = run(
                "INSERT INTO attachments (id, page_id, filename, folded_name, current_version_id) "
                "SELECT gen_random_uuid(), id, :name, :folded, gen_random_uuid() FROM pages RETURNING id",
                name=name, folded=name,
            ).scalar()
            for number in (1, 2):
                version_id = run(
                    "INSERT INTO attachment_versions "
                    "(id, attachment_id, version_number, content_type, file_size, storage_path) "
                    "VALUES (gen_random_uuid(), :attachment_id, :number, :content_type, 1, :path) RETURNING id",
                    attachment_id=attachment_id, number=number, content_type=content_type, path=f"{name}/{number}",
                ).scalar()
                run(
                    "UPDATE attachments SET current_version_id = :version_id WHERE id = :attachment_id",
                    version_id=version_id, attachment_id=attachment_id,
                )
        run(
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, source_type, attachment_id, "
            "attachment_version_id, embedding, dimension) "
            "SELECT gen_random_uuid(), a.page_id, p.hub_id, 0, 'report text', 'attachment', a.id, "
            "a.current_version_id, CAST(:vector AS vector), 16 "
            "FROM attachments a JOIN pages p ON p.id = a.page_id WHERE a.filename = 'report.pdf'",
            vector=vector,
        )

        command.upgrade(config, "head")
        versions = run(
            "SELECT a.filename, v.version_number, v.has_been_current, v.id = a.current_version_id, w.state "
            "FROM attachments a JOIN attachment_versions v ON v.attachment_id = a.id "
            "LEFT JOIN indexing_work w ON w.attachment_version_id = v.id AND NOT w.rebuild ORDER BY a.filename, v.version_number"
        ).all()
        return versions, run("SELECT id FROM hubs").scalar()

    async with empty_schema.begin() as connection:
        versions, hub_id = await connection.run_sync(migrate)

    # The newest is current; every version was seen by every reader until now; the searchable ones were indexed.
    assert [tuple(row) for row in versions] == [
        ("chart.png", 1, True, False, None),
        ("chart.png", 2, True, True, None),
        ("report.pdf", 1, True, False, "done"),
        ("report.pdf", 2, True, True, "done"),
    ]
    index = make_search_index(async_sessionmaker(empty_schema, expire_on_commit=False))
    assert [passage.text for passage in await index.search("report text", [hub_id])] == ["report text"]


async def test_after_the_migration_rebuild_work_waits_for_every_current_version_and_then_no_passage_carries_a_title(
    empty_schema,
):
    vectors = {
        words: Vector._to_db(pad_vector(await fake_embedding().aembed_query(words)), MAX_EMBEDDING_DIM)
        for words in ("# Plans\n\nplans text", "report text")
    }

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0020")
        run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
        run("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')")
        page_id = run(
            "INSERT INTO pages (id, hub_id, title, content) SELECT gen_random_uuid(), id, 'Plans', 'plans text' "
            "FROM hubs RETURNING id"
        ).scalar()
        for number in (1, 2):
            version_id = run(
                "INSERT INTO page_versions (id, page_id, version_number, title, content, is_latest, has_been_current) "
                "VALUES (gen_random_uuid(), :page_id, :number, 'Plans', :content, :is_latest, true) RETURNING id",
                page_id=page_id, number=number, content="old text" if number == 1 else "plans text",
                is_latest=number == 2,
            ).scalar()
            run("INSERT INTO indexing_work (id, page_version_id, state, attempts, due_at) "
                "VALUES (gen_random_uuid(), :version_id, 'done', 1, now())", version_id=version_id)
        run("UPDATE pages SET current_version_id = :version_id", version_id=version_id)
        # Made before the title was kept out of passages: the title leads the first passage.
        run(
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, source_type, page_version_id, "
            "embedding, dimension) SELECT gen_random_uuid(), id, hub_id, 0, :content, 'page', current_version_id, "
            "CAST(:vector AS vector), 16 FROM pages",
            content="# Plans\n\nplans text", vector=vectors["# Plans\n\nplans text"],
        )
        for name, content_type in (("report.pdf", "application/pdf"), ("chart.png", "image/png")):
            attachment_id = run(
                "INSERT INTO attachments (id, page_id, filename, folded_name) "
                "VALUES (gen_random_uuid(), :page_id, :name, :folded) RETURNING id",
                page_id=page_id, name=name, folded=name,
            ).scalar()
            version_id = run(
                "INSERT INTO attachment_versions "
                "(id, attachment_id, version_number, content_type, file_size, storage_path, has_been_current) "
                "VALUES (gen_random_uuid(), :attachment_id, 1, :content_type, 1, :path, true) RETURNING id",
                attachment_id=attachment_id, content_type=content_type, path=name,
            ).scalar()
            run("UPDATE attachments SET current_version_id = :version_id WHERE id = :attachment_id",
                version_id=version_id, attachment_id=attachment_id)
        run(
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, source_type, attachment_id, "
            "attachment_version_id, embedding, dimension) "
            "SELECT gen_random_uuid(), a.page_id, p.hub_id, 0, 'report text', 'attachment', a.id, "
            "a.current_version_id, CAST(:vector AS vector), 16 "
            "FROM attachments a JOIN pages p ON p.id = a.page_id WHERE a.filename = 'report.pdf'",
            vector=vectors["report text"],
        )

        command.upgrade(config, "head")
        waiting = run(
            "SELECT coalesce(pv.content, av.storage_path), w.state FROM indexing_work w "
            "LEFT JOIN page_versions pv ON pv.id = w.page_version_id "
            "LEFT JOIN attachment_versions av ON av.id = w.attachment_version_id "
            "WHERE w.rebuild ORDER BY 1"
        ).all()
        return waiting, run("SELECT id FROM hubs").scalar()

    async with empty_schema.begin() as connection:
        waiting, hub_id = await connection.run_sync(migrate)

    # Each current version of a searchable type waits for its rebuild; the image gives no passages to rebuild.
    assert [tuple(row) for row in waiting] == [("plans text", "queued"), ("report.pdf", "queued")]
    sessions = async_sessionmaker(empty_schema, expire_on_commit=False)
    storage = FakeStorageService()
    await storage.upload_file("report.pdf", b"report text")
    index = make_search_index(sessions, storage=storage)
    # Until it is rebuilt, every version answers from the passages it had.
    assert sorted(p.text for p in await index.search("plans text", [hub_id])) == ["# Plans\n\nplans text", "report text"]

    worker = IndexingWorker(session_factory=sessions, search_index=index, now=lambda: datetime.now(UTC))
    while await worker.step() is not None:
        pass

    assert sorted(p.text for p in await index.search("plans text", [hub_id])) == ["plans text", "report text"]
    async with empty_schema.connect() as connection:
        passages = (await connection.execute(text("SELECT content FROM page_chunks"))).scalars().all()
    assert sorted(passages) == ["plans text", "report text"]
