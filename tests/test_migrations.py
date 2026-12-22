"""The migrations and the models describe the same database.

The other tests build their tables straight from the models, so nothing else
would notice a model changed without a migration, or a migration that builds
something the models do not describe.
"""

import importlib.util
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from pgvector import Vector
from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from course_work.database import Base
from course_work.models import (
    VERSIONS_ARE_NEVER_CHANGED,
    WikiSettings,
    PageChunk,
    RegisteredModel,
    RegisteredProvider,
)
from course_work.services.indexing import IndexingWorker
from tests.fakes import (
    FakeProviders,
    FakeStorageService,
    fake_embedding,
    make_search_index,
    register_the_tests_providers,
)
from tests.search_index import add_hub, add_page, index_page


def _stored_before_0048(vector: list[float]) -> str:
    """A vector as page_chunks stored it before migration 0048: padded with zeros to 4096."""
    return Vector._to_db(vector + [0.0] * (4096 - len(vector)), 4096)


MIGRATION_0047 = Path(__file__).parent.parent / "migrations" / "versions" / "0047_versions_are_never_changed.py"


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
        command.upgrade(config, "0019")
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
    vector = _stored_before_0048(await fake_embedding().aembed_query("plans text"))

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0020")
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
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, words, source_type, embedding, dimension) "
            "SELECT gen_random_uuid(), id, hub_id, 0, 'plans text', '{plans,text}', 'page', CAST(:vector AS vector), 16 "
            "FROM pages",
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
    # Made before passages recorded their model, it records the installation's default embedding model, which made
    # it, and is found.
    sessions = async_sessionmaker(empty_schema, expire_on_commit=False)
    await register_the_tests_providers(sessions)
    index = make_search_index(sessions)
    assert [p.text for p in await index.search("plans text", [hub_id])] == ["plans text"]
    assert [p.text for p in await index.word_search("plans", [hub_id], limit=10)] == ["plans text"]


async def test_after_the_current_attachment_version_came_every_attachment_answers_from_its_newest_version(empty_schema):
    vector = _stored_before_0048(await fake_embedding().aembed_query("report text"))

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0021")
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
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, words, source_type, attachment_id, "
            "attachment_version_id, embedding, dimension) "
            "SELECT gen_random_uuid(), a.page_id, p.hub_id, 0, 'report text', '{report,text}', 'attachment', a.id, "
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
    # Made before passages recorded their model, it records the installation's default embedding model, which made
    # it, and is found.
    sessions = async_sessionmaker(empty_schema, expire_on_commit=False)
    await register_the_tests_providers(sessions)
    index = make_search_index(sessions)
    assert [p.text for p in await index.search("report text", [hub_id])] == ["report text"]
    assert [p.text for p in await index.word_search("report", [hub_id], limit=10)] == ["report text"]


async def test_after_the_migration_rebuild_work_waits_for_every_current_version_and_then_no_passage_carries_a_title(
    empty_schema,
):
    vectors = {
        words: _stored_before_0048(await fake_embedding().aembed_query(words))
        for words in ("# Plans\n\nplans text", "report text")
    }

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0022")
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
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, words, source_type, page_version_id, "
            "embedding, dimension) SELECT gen_random_uuid(), id, hub_id, 0, :content, '{plans,text}', 'page', "
            "current_version_id, CAST(:vector AS vector), 16 FROM pages",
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
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, words, source_type, attachment_id, "
            "attachment_version_id, embedding, dimension) "
            "SELECT gen_random_uuid(), a.page_id, p.hub_id, 0, 'report text', '{report,text}', 'attachment', a.id, "
            "a.current_version_id, CAST(:vector AS vector), 16 "
            "FROM attachments a JOIN pages p ON p.id = a.page_id WHERE a.filename = 'report.pdf'",
            vector=vectors["report text"],
        )

        # Up to the last migration before waiting rebuild work was removed (0038).
        command.upgrade(config, "0037")
        waiting = run(
            "SELECT coalesce(pv.content, av.storage_path), w.state FROM indexing_work w "
            "LEFT JOIN page_versions pv ON pv.id = w.page_version_id "
            "LEFT JOIN attachment_versions av ON av.id = w.attachment_version_id "
            "WHERE w.rebuild ORDER BY 1"
        ).all()
        # The rebuild below writes vectors as today's code does, 1024 wide (0048).
        run("ALTER TABLE page_chunks ALTER COLUMN embedding TYPE vector(1024) USING subvector(embedding, 1, 1024)")
        return waiting, run("SELECT id FROM hubs").scalar()

    async with empty_schema.begin() as connection:
        waiting, hub_id = await connection.run_sync(migrate)

    # Each current version of a searchable type waits for its rebuild; the image gives no passages to rebuild.
    assert [tuple(row) for row in waiting] == [("plans text", "queued"), ("report.pdf", "queued")]
    sessions = async_sessionmaker(empty_schema, expire_on_commit=False)
    storage = FakeStorageService()
    await storage.upload_file("report.pdf", b"report text")
    # The registry (0061) and the wiki-wide settings (0071), which came in the database later, as the code of today
    # reads them.
    async with empty_schema.begin() as connection:
        for table in (RegisteredProvider.__table__, RegisteredModel.__table__, WikiSettings.__table__):
            await connection.run_sync(table.create)
    await register_the_tests_providers(sessions)
    index = make_search_index(sessions, storage=storage)
    # Until it is rebuilt, a version answers from nothing: its passages were made before they recorded their model.
    assert await index.search("plans text", [hub_id]) == []

    worker = IndexingWorker(session_factory=sessions, search_index=index, now=lambda: datetime.now(UTC))
    while await worker.step() is not None:
        pass

    assert sorted(p.text for p in await index.search("plans text", [hub_id])) == ["plans text", "report text"]
    assert sorted(p.text for p in await index.word_search("text", [hub_id], limit=10)) == ["plans text", "report text"]
    async with empty_schema.connect() as connection:
        passages = (await connection.execute(text("SELECT content, words FROM page_chunks"))).all()
    # The rebuilt passages have their words, made from their text.
    assert sorted(tuple(row) for row in passages) == [
        ("plans text", ["plans", "text"]),
        ("report text", ["report", "text"]),
    ]


OLD_PASSAGES = ["Invoice INV-2024/07 is paid", "Įmonė pateikia ataskaitą", "МОЙ отчёт", "naïve_café, 3½ — ok", "— … —"]


def _passages_written_before_word_search(connection) -> None:
    """Upgrades to 0017, before passages had words, and writes OLD_PASSAGES there, each with a vector of 1024
    dimensions padded to the 4096 stored then, on one page of hub 'Old' whose one version holds them."""
    command.upgrade(_alembic(connection), "0017")
    run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
    run("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Old')")
    run("INSERT INTO pages (id, hub_id, title) SELECT gen_random_uuid(), id, 'Old page' FROM hubs")
    run(
        "INSERT INTO page_versions (id, page_id, version_number, title, content, is_latest) "
        "SELECT gen_random_uuid(), id, 1, 'Old page', :content, true FROM pages",
        content="|".join(OLD_PASSAGES),
    )
    for position, content in enumerate(OLD_PASSAGES):
        run(
            "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, source_type, embedding, dimension) "
            "SELECT gen_random_uuid(), id, hub_id, :position, :content, 'page', "
            "(array_fill(CAST(:value AS real), ARRAY[1024]) || array_fill(0::real, ARRAY[3072]))::vector, 1024 FROM pages",
            position=position, content=content, value=position + 0.5,
        )


async def test_upgraded_a_passage_written_before_word_search_is_found_by_its_words_as_a_fresh_indexing_would_be(
    empty_schema,
):
    def migrate(connection):
        _passages_written_before_word_search(connection)
        command.upgrade(_alembic(connection), "head")
        # Their model is the index's below; a search finds only passages that record the model it searches by, its
        # provider and its name.
        connection.execute(text("UPDATE page_chunks SET embedding_provider = 'local', embedding_model = 'fake-embedding'"))
        return connection.execute(text("SELECT id FROM hubs")).scalar()

    async with empty_schema.begin() as connection:
        old_hub = await connection.run_sync(migrate)

    sessions = async_sessionmaker(empty_schema, expire_on_commit=False)
    await register_the_tests_providers(sessions)
    index = make_search_index(sessions, embedding=fake_embedding(size=1024))  # the model of OLD_PASSAGES
    for question, found in [
        ("inv 2024", ["Invoice INV-2024/07 is paid"]),
        ("IMONE", ["Įmonė pateikia ataskaitą"]),
        ("мой", ["МОЙ отчёт"]),
        ("cafe", ["naïve_café, 3½ — ok"]),
    ]:
        assert [p.text for p in await index.word_search(question, [old_hub], limit=10)] == found, question

    # The same text made current afresh gets the same words.
    fresh_hub = await add_hub(sessions, "Fresh")
    await index_page(index, sessions, await add_page(sessions, fresh_hub, "|".join(OLD_PASSAGES), title="Fresh page"))
    async with sessions() as session:
        rows = (await session.execute(select(PageChunk.hub_id, PageChunk.content, PageChunk.words))).all()
    migrated = {content: words for hub_id, content, words in rows if hub_id == old_hub}
    synced = {content: words for hub_id, content, words in rows if hub_id == fresh_hub}
    assert migrated == synced
    assert set(migrated) == set(OLD_PASSAGES)


async def test_undone_the_words_of_passages_are_dropped_and_the_passages_and_their_vectors_stay(empty_schema):
    def migrate(connection):
        _passages_written_before_word_search(connection)
        passages = "SELECT id, page_id, hub_id, chunk_index, content, embedding::text, dimension FROM page_chunks ORDER BY id"
        before = connection.execute(text(passages)).all()
        config = _alembic(connection)
        command.upgrade(config, "head")
        command.downgrade(config, "0018")
        after = connection.execute(text(passages)).all()
        words = connection.execute(text("SELECT DISTINCT words FROM page_chunks")).scalars().all()
        return before, after, words

    async with empty_schema.begin() as connection:
        before, after, words = await connection.run_sync(migrate)

    assert after == before
    assert len(before) == len(OLD_PASSAGES)
    assert words == [[]]


async def test_a_hub_that_existed_before_hubs_had_a_model_policy_is_local_only_with_the_installations_defaults(
    empty_schema,
):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0025")
        connection.execute(text("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')"))
        command.upgrade(config, "0036")
        return connection.execute(
            text(
                "SELECT name, model_policy::text, answering_provider, answering_model, embedding_provider, "
                "embedding_model FROM hubs"
            )
        ).all()

    async with empty_schema.begin() as connection:
        hubs = await connection.run_sync(migrate)

    # An empty answering or embedding model is the installation's default.
    assert [tuple(hub) for hub in hubs] == [("Research", "local_only", None, None, None, None)]


async def test_every_hub_gets_its_embedding_model_by_name_the_installations_default_where_it_named_none_and_keeps_its_policy(
    empty_schema,
):
    """The installation's default embedding model is the one tests/providers.toml registers: "fake-embedding" of
    "local"."""

    def hubs(connection) -> dict[str, tuple]:
        return {
            name: tuple(rest)
            for name, *rest in connection.execute(
                text(
                    "SELECT name, model_policy::text, answering_provider, answering_model, embedding_provider, "
                    "embedding_model FROM hubs"
                )
            )
        }

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0036")
        connection.execute(
            text(
                "INSERT INTO hubs (id, name, model_policy, answering_provider, answering_model, embedding_provider, "
                "embedding_model) VALUES "
                "(gen_random_uuid(), 'Research', 'local_only', NULL, NULL, NULL, NULL), "
                "(gen_random_uuid(), 'Sales', 'any_configured_provider', 'cloud', 'cloud-answering', NULL, NULL), "
                "(gen_random_uuid(), 'Tea', 'any_configured_provider', NULL, NULL, 'cloud', 'cloud-embedding')"
            )
        )
        command.upgrade(config, "head")
        upgraded = hubs(connection)
        command.downgrade(config, "0036")
        undone = hubs(connection)
        command.upgrade(config, "head")
        return upgraded, undone, hubs(connection)

    async with empty_schema.begin() as connection:
        upgraded, undone, again = await connection.run_sync(migrate)

    assert upgraded == {
        "Research": ("local_only", None, None, "local", "fake-embedding"),
        "Sales": ("any_configured_provider", "cloud", "cloud-answering", "local", "fake-embedding"),
        "Tea": ("any_configured_provider", None, None, "cloud", "cloud-embedding"),
    }
    # Undone, the installation's default is named by none again.
    assert undone == {
        "Research": ("local_only", None, None, None, None),
        "Sales": ("any_configured_provider", "cloud", "cloud-answering", None, None),
        "Tea": ("any_configured_provider", None, None, "cloud", "cloud-embedding"),
    }
    assert again == upgraded


async def test_the_scans_model_is_dropped_with_its_marks_of_replaced_models_and_comes_back_empty_when_undone(
    empty_schema,
):
    def migrate(connection):
        config = _alembic(connection)
        run = connection.execute
        command.upgrade(config, "0034")
        run(
            text(
                "INSERT INTO hubs (id, name, model_policy, answering_provider, answering_model, scan_provider, "
                "scan_model, replaced_models) VALUES (gen_random_uuid(), 'Tea', 'any_configured_provider', 'cloud', "
                "'cloud-answering', 'local', 'local-answering', CAST(:replaced AS jsonb))"
            ),
            {
                "replaced": '[{"use": "scan", "provider": "cloud", "name": "cloud-answering"}, '
                '{"use": "embedding", "provider": "cloud", "name": "cloud-embedding"}]'
            },
        )
        command.upgrade(config, "0035")
        upgraded = (
            {column["name"] for column in inspect(connection).get_columns("hubs")},
            run(text("SELECT answering_provider, answering_model, replaced_models FROM hubs")).one(),
        )
        command.downgrade(config, "0034")
        undone = run(text("SELECT scan_provider, scan_model FROM hubs")).one()
        command.upgrade(config, "head")
        return upgraded, undone

    async with empty_schema.begin() as connection:
        (columns, hub), undone = await connection.run_sync(migrate)

    # The hub answers, and so scans, by the model it answered by.
    assert {"scan_provider", "scan_model"} & columns == set()
    assert tuple(hub) == (
        "cloud",
        "cloud-answering",
        [{"use": "embedding", "provider": "cloud", "name": "cloud-embedding"}],
    )
    assert tuple(undone) == (None, None)


async def test_the_marks_of_replaced_models_are_dropped_and_come_back_empty_when_undone(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        run = connection.execute
        command.upgrade(config, "0035")
        run(
            text(
                "INSERT INTO hubs (id, name, model_policy, answering_provider, answering_model, replaced_models) "
                "VALUES (gen_random_uuid(), 'Tea', 'any_configured_provider', 'cloud', 'cloud-answering', "
                "CAST(:replaced AS jsonb))"
            ),
            {"replaced": '[{"use": "embedding", "provider": "cloud", "name": "cloud-embedding"}]'},
        )
        command.upgrade(config, "head")
        upgraded = (
            {column["name"] for column in inspect(connection).get_columns("hubs")},
            run(text("SELECT name, answering_provider, answering_model FROM hubs")).one(),
        )
        command.downgrade(config, "0035")
        undone = run(text("SELECT replaced_models FROM hubs")).scalar_one()
        command.upgrade(config, "head")
        return upgraded, undone

    async with empty_schema.begin() as connection:
        (columns, hub), undone = await connection.run_sync(migrate)

    assert "replaced_models" not in columns
    assert tuple(hub) == ("Tea", "cloud", "cloud-answering")
    assert undone == []


async def test_passages_that_record_no_model_get_the_default_embedding_model_waiting_rebuilds_go_and_nothing_is_rebuilt(
    empty_schema,
):
    """The installation's default embedding model is the one tests/providers.toml registers: "fake-embedding" of
    "local"."""
    vector = _stored_before_0048(await fake_embedding().aembed_query("plans text"))

    def passages(connection) -> list[tuple]:
        return [
            tuple(row)
            for row in connection.execute(
                text("SELECT content, embedding_provider, embedding_model FROM page_chunks ORDER BY content")
            )
        ]

    def work(connection) -> list[tuple]:
        return [
            tuple(row)
            for row in connection.execute(
                text("SELECT rebuild, state::text FROM indexing_work ORDER BY rebuild, state::text")
            )
        ]

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0037")
        run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
        run(
            "INSERT INTO hubs (id, name, model_policy, embedding_provider, embedding_model) VALUES "
            "(gen_random_uuid(), 'Research', 'local_only', 'local', 'fake-embedding')"
        )
        page_id = run(
            "INSERT INTO pages (id, hub_id, title, content) SELECT gen_random_uuid(), id, 'Plans', 'plans text' "
            "FROM hubs RETURNING id"
        ).scalar()
        version_id = run(
            "INSERT INTO page_versions (id, page_id, version_number, title, content, is_latest, has_been_current) "
            "VALUES (gen_random_uuid(), :page_id, 1, 'Plans', 'plans text', true, true) RETURNING id",
            page_id=page_id,
        ).scalar()
        run("UPDATE pages SET current_version_id = :version_id", version_id=version_id)
        for position, (content, provider, model) in enumerate(
            [("plans text", None, None), ("cloud text", "cloud", "cloud-embedding")]
        ):
            run(
                "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, words, source_type, "
                "page_version_id, embedding, dimension, embedding_provider, embedding_model) "
                "SELECT gen_random_uuid(), id, hub_id, :position, :content, '{plans,text}', 'page', "
                "current_version_id, CAST(:vector AS vector), 16, :provider, :model FROM pages",
                position=position, content=content, vector=vector, provider=provider, model=model,
            )
        for rebuild, state in [(False, "queued"), (False, "done"), (True, "queued"), (True, "indexing"), (True, "done")]:
            run(
                "INSERT INTO indexing_work (id, page_version_id, state, attempts, due_at, rebuild) "
                "VALUES (gen_random_uuid(), :version_id, :state, 0, now(), :rebuild)",
                version_id=version_id, state=state, rebuild=rebuild,
            )
        command.upgrade(config, "head")
        upgraded = passages(connection), work(connection)
        command.downgrade(config, "0037")
        undone = passages(connection), work(connection)
        command.upgrade(config, "head")
        return upgraded, undone, (passages(connection), work(connection)), run("SELECT id FROM hubs").scalar()

    async with empty_schema.begin() as connection:
        upgraded, undone, again, hub_id = await connection.run_sync(migrate)

    assert upgraded == (
        [("cloud text", "cloud", "cloud-embedding"), ("plans text", "local", "fake-embedding")],
        # Rebuild work that waited is gone; the rest stays.
        [(False, "done"), (False, "queued"), (True, "done")],
    )
    # Undone, the passages keep the model they record now; the rebuild work removed does not come back.
    assert undone == upgraded
    assert again == upgraded
    # Found at once, by the default embedding model: nothing was rebuilt, and nothing was sent anywhere.
    sessions = async_sessionmaker(empty_schema, expire_on_commit=False)
    await register_the_tests_providers(sessions)
    providers = FakeProviders(sessions)
    index = make_search_index(sessions, providers=providers)
    assert [p.text for p in await index.search("plans text", [hub_id])] == ["plans text"]
    assert providers.local.embedding.received == ["plans text"]


async def test_a_record_made_while_the_period_not_set_was_180_days_keeps_its_time_and_a_set_period_stays(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0039")
        run = connection.execute
        run(text("INSERT INTO users (id, email, password_hash) VALUES (gen_random_uuid(), 'ed@example.com', 'x')"))
        run(text("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')"))
        run(
            text(
                "INSERT INTO question_records (id, asker_id, hub_id, question, found, answer, named, invented, model, "
                "asked_at, took_ms, \"end\", reason, kept_until) SELECT gen_random_uuid(), users.id, hubs.id, 'q', "
                "'[]', 'a', '[]', '[]', NULL, '2026-11-01T09:00:00Z', 10, 'answered', NULL, "
                "'2026-11-01T09:00:00Z'::timestamptz + interval '180 days' FROM users, hubs"
            )
        )
        run(text("INSERT INTO question_records_period (id, days) VALUES (1, 30)"))
        command.upgrade(config, "0070")
        return (
            run(text("SELECT kept_until FROM question_records")).scalars().all(),
            run(text("SELECT days FROM question_records_period")).scalars().all(),
        )

    async with empty_schema.begin() as connection:
        kept_until, period = await connection.run_sync(migrate)

    assert kept_until == [datetime(2027, 4, 30, 9, tzinfo=UTC)]
    assert period == [30]


async def test_a_record_made_before_every_field_of_fr_20_was_kept_keeps_its_time_as_the_total_and_has_none_of_the_rest(
    empty_schema,
):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0041")
        run = connection.execute
        run(text("INSERT INTO users (id, email, password_hash) VALUES (gen_random_uuid(), 'ed@example.com', 'x')"))
        run(text("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')"))
        run(
            text(
                "INSERT INTO question_records (id, asker_id, hub_id, question, found, answer, named, invented, model, "
                "asked_at, took_ms, \"end\", reason, kept_until) SELECT gen_random_uuid(), users.id, hubs.id, 'q', "
                "'[]', 'a', '[]', '[]', 'local-answering', '2026-11-01T09:00:00Z', 1234, 'answered', NULL, "
                "'2027-11-01T09:00:00Z' FROM users, hubs"
            )
        )
        command.upgrade(config, "head")
        return run(
            text(
                "SELECT total_ms, session_id, prompt_version, provider, location, search_ms, first_words_ms, "
                "tokens_in, tokens_out, model FROM question_records"
            )
        ).all()

    async with empty_schema.begin() as connection:
        rows = await connection.run_sync(migrate)

    assert [tuple(row) for row in rows] == [(1234, None, None, None, None, None, None, None, None, "local-answering")]


async def test_settings_of_before_the_neighbours_get_the_default_two_records_no_marks_and_both_stay_when_it_is_undone(
    empty_schema,
):
    tables = ("assistant_settings", "question_records")

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0068")
        run = connection.execute
        run(text("INSERT INTO users (id, email, password_hash) VALUES (gen_random_uuid(), 'ed@example.com', 'x')"))
        run(text("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')"))
        run(
            text(
                "INSERT INTO assistant_settings (id, chat_exchanges_sent, sentences_given, prompt_max_tokens, "
                "question_max_chars, answer_first_token_wait_seconds, answer_between_tokens_wait_seconds) "
                "VALUES (1, 3, 7, 16500, 2000, 120, 60)"
            )
        )
        run(
            text(
                "INSERT INTO question_records (id, asker_id, hub_id, question, found, answer, named, invented, "
                "reranking_scores, asked_at, total_ms, \"end\", kept_until) SELECT gen_random_uuid(), users.id, "
                "hubs.id, 'q', '[]', 'a', '[1]', '[]', '[0.9, 0.7]', '2026-12-01T09:00:00Z', 10, 'answered', "
                "'2027-12-01T09:00:00Z' FROM users, hubs"
            )
        )
        command.upgrade(config, "0070")
        upgraded = (
            run(text("SELECT sentences_given, neighbours_each_side FROM assistant_settings")).all(),
            run(text("SELECT reranking_scores, given_as FROM question_records")).all(),
        )
        command.downgrade(config, "0068")
        columns = {table: {c["name"] for c in inspect(connection).get_columns(table)} for table in tables}
        undone = (
            run(text("SELECT sentences_given FROM assistant_settings")).scalars().all(),
            run(text("SELECT reranking_scores FROM question_records")).scalars().all(),
        )
        return upgraded, columns, undone

    async with empty_schema.begin() as connection:
        upgraded, columns, undone = await connection.run_sync(migrate)

    # What was set keeps its values and gets the default of two neighbours; a record made before has no marks and is
    # as it was.
    assert [[tuple(row) for row in rows] for rows in upgraded] == [[(7, 2)], [([0.9, 0.7], None)]]
    # Undone, the setting and the marks are gone, and what was stored before stays.
    assert "neighbours_each_side" not in columns["assistant_settings"] and "given_as" not in columns["question_records"]
    assert "answer_cut" not in columns["question_records"]
    assert undone == ([7], [[0.9, 0.7]])


async def test_a_record_of_before_the_answer_cut_is_not_cut_and_stays_when_it_is_undone_from_the_joined_head(
    empty_schema,
):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0069")
        run = connection.execute
        run(text("INSERT INTO users (id, email, password_hash) VALUES (gen_random_uuid(), 'ed@example.com', 'x')"))
        run(text("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')"))
        run(
            text(
                "INSERT INTO question_records (id, asker_id, hub_id, question, found, answer, named, invented, "
                "reranking_scores, given_as, asked_at, total_ms, \"end\", kept_until) SELECT gen_random_uuid(), "
                "users.id, hubs.id, 'q', '[]', 'a', '[1]', '[]', '[0.9]', '[\"chosen\"]', '2026-12-01T09:00:00Z', 10, "
                "'answered', '2027-12-01T09:00:00Z' FROM users, hubs"
            )
        )
        # The revision that joins the two, whatever has been added after it.
        command.upgrade(config, "0070")
        heads = run(text("SELECT version_num FROM alembic_version")).scalars().all()
        upgraded = run(text("SELECT answer, answer_cut FROM question_records")).all()
        command.downgrade(config, "0069")
        parted = sorted(run(text("SELECT version_num FROM alembic_version")).scalars().all())
        command.downgrade(config, "0069_answer_cut@-1")
        left = run(text("SELECT version_num FROM alembic_version")).scalars().all()
        columns = {c["name"] for c in inspect(connection).get_columns("question_records")}
        undone = run(text("SELECT answer, given_as FROM question_records")).all()
        return heads, upgraded, parted, left, columns, undone

    async with empty_schema.begin() as connection:
        heads, upgraded, parted, left, columns, undone = await connection.run_sync(migrate)

    # One head, joining the neighbours and the answer cut; a record made before is not cut.
    assert heads == ["0070"]
    assert [tuple(row) for row in upgraded] == [("a", False)]
    # The join undone, the two are heads again; the answer cut undone on its own, the mark of the cut is gone, the
    # neighbours stay and the record stays with its marks.
    assert parted == ["0069", "0069_answer_cut"]
    assert left == ["0069"]
    assert "answer_cut" not in columns
    assert [tuple(row) for row in undone] == [("a", ["chosen"])]


def _question_records_triggers(connection) -> list:
    """How the database refuses to change a question record: each trigger on the table as the database states it, and
    the body of the function it runs."""
    return connection.execute(
        text(
            "SELECT pg_get_triggerdef(pg_trigger.oid), pg_proc.prosrc FROM pg_trigger "
            "JOIN pg_proc ON pg_proc.oid = tgfoid "
            "WHERE tgrelid = 'question_records'::regclass AND NOT tgisinternal ORDER BY tgname"
        )
    ).all()


async def test_the_migrations_and_the_models_refuse_to_change_a_question_record_by_the_same_triggers(empty_schema):
    def migrated_then_created(connection):
        config = _alembic(connection)
        command.upgrade(config, "head")
        migrated = _question_records_triggers(connection)
        command.downgrade(config, "base")
        Base.metadata.create_all(connection)
        return migrated, _question_records_triggers(connection)

    async with empty_schema.begin() as connection:
        migrated, created = await connection.run_sync(migrated_then_created)

    assert len(migrated) == 2
    assert migrated == created


async def test_undone_the_question_records_can_be_changed_again(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "head")
        command.downgrade(config, "0040")
        return _question_records_triggers(connection)

    async with empty_schema.begin() as connection:
        assert await connection.run_sync(migrate) == []


def _versions_triggers(connection) -> list:
    """How the database keeps versions as saved: each trigger on page_versions and attachment_versions as the database
    states it, and the body of the function it runs."""
    return connection.execute(
        text(
            "SELECT pg_get_triggerdef(pg_trigger.oid), pg_proc.prosrc FROM pg_trigger "
            "JOIN pg_proc ON pg_proc.oid = tgfoid "
            "WHERE tgrelid IN ('page_versions'::regclass, 'attachment_versions'::regclass) AND NOT tgisinternal "
            "ORDER BY tgname"
        )
    ).all()


def test_the_migration_holds_the_same_version_triggers_as_the_model():
    spec = importlib.util.spec_from_file_location("migration_0047", MIGRATION_0047)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    assert migration.VERSIONS_ARE_NEVER_CHANGED == VERSIONS_ARE_NEVER_CHANGED


async def test_the_migrations_and_the_models_keep_versions_by_the_same_triggers(empty_schema):
    def migrated_then_created(connection):
        config = _alembic(connection)
        command.upgrade(config, "head")
        migrated = _versions_triggers(connection)
        command.downgrade(config, "base")
        Base.metadata.create_all(connection)
        return migrated, _versions_triggers(connection)

    async with empty_schema.begin() as connection:
        migrated, created = await connection.run_sync(migrated_then_created)

    assert len(migrated) == 4
    assert migrated == created


async def test_undone_versions_can_be_changed_again(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "head")
        command.downgrade(config, "0046")
        return _versions_triggers(connection), connection.scalar(
            text("SELECT count(*) FROM pg_proc WHERE proname = 'versions_are_never_changed'")
        )

    async with empty_schema.begin() as connection:
        assert await connection.run_sync(migrate) == ([], 0)


def _a_passage_of(connection, dimension: int) -> None:
    """Upgrades to 0047 and writes one passage whose vector holds `dimension` numbers 1, 2, 3, ... padded to 4096."""
    command.upgrade(_alembic(connection), "0047")
    run = lambda sql, **values: connection.execute(text(sql), values)  # noqa: E731
    run("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Old')")
    run("INSERT INTO pages (id, hub_id, title) SELECT gen_random_uuid(), id, 'Old page' FROM hubs")
    run(
        "INSERT INTO page_chunks (id, page_id, hub_id, chunk_index, content, source_type, words, embedding, dimension) "
        "SELECT gen_random_uuid(), id, hub_id, 0, 'old text', 'page', '{}', "
        "(ARRAY(SELECT generate_series(1, :dimension)::real) || array_fill(0::real, ARRAY[4096 - :dimension]))::vector, "
        ":dimension FROM pages",
        dimension=dimension,
    )


async def test_a_passage_keeps_its_1024_numbers_and_gets_its_padding_back_when_undone(empty_schema):
    def migrate(connection):
        _a_passage_of(connection, 1024)
        before = connection.execute(text("SELECT embedding::text FROM page_chunks")).scalar()
        config = _alembic(connection)
        command.upgrade(config, "head")
        upgraded = connection.execute(text("SELECT embedding::real[] FROM page_chunks")).scalar()
        command.downgrade(config, "0047")
        return before, upgraded, connection.execute(text("SELECT embedding::text FROM page_chunks")).scalar()

    async with empty_schema.begin() as connection:
        before, upgraded, undone = await connection.run_sync(migrate)

    assert upgraded == [float(n) for n in range(1, 1025)]
    assert undone == before


async def test_the_migration_refuses_while_a_passage_has_more_than_1024_dimensions(empty_schema):
    def migrate(connection):
        _a_passage_of(connection, 1536)
        command.upgrade(_alembic(connection), "head")

    async with empty_schema.begin() as connection:
        with pytest.raises(RuntimeError, match="1 passages have vectors of more than 1024 dimensions"):
            await connection.run_sync(migrate)


async def test_the_wiki_wide_settings_move_into_one_row_and_come_back_when_it_is_undone(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0070")
        run = connection.execute
        run(
            text("INSERT INTO two_step_sign_in_settings (id, required, remembered_browser_days) VALUES (1, true, NULL)")
        )
        run(text("INSERT INTO period_of_restoring (id, days) VALUES (1, 10)"))
        run(
            text(
                "INSERT INTO mail_settings (id, host, port, tls, username, password, timeout_seconds, sender) "
                "VALUES (1, 'mail.example.com', 587, 'starttls', NULL, 'c2VjcmV0', 30, 'wiki@example.com')"
            )
        )
        command.upgrade(config, "head")
        upgraded = run(
            text(
                "SELECT two_step_required, remembered_browser_days, restoring_days, mail_host, mail_tls, "
                "mail_username, mail_password, failed_sign_ins FROM wiki_settings"
            )
        ).all()
        tables = set(inspect(connection).get_table_names())
        command.downgrade(config, "0070")
        undone = (
            run(text("SELECT required, remembered_browser_days FROM two_step_sign_in_settings")).all(),
            run(text("SELECT days FROM period_of_restoring")).all(),
            run(text("SELECT host, username, password FROM mail_settings")).all(),
            run(text("SELECT count(*) FROM lockout_settings")).scalar(),
        )
        return upgraded, tables, undone

    async with empty_schema.begin() as connection:
        upgraded, tables, undone = await connection.run_sync(migrate)

    # What was set is carried over, a remembering switched off as 0 days; a group never set stays empty.
    assert [tuple(row) for row in upgraded] == [
        (True, 0, 10, "mail.example.com", "starttls", None, "c2VjcmV0", None)
    ]
    assert {"period_of_restoring", "mail_settings", "switched_off_providers"}.isdisjoint(tables)
    # Undone, each table gets back what was set, and a group never set has no row.
    assert [[tuple(row) for row in rows] for rows in undone[:3]] == [
        [(True, None)],
        [(10,)],
        [("mail.example.com", None, "c2VjcmV0")],
    ]
    assert undone[3] == 0


async def test_the_migration_refuses_while_a_provider_switched_off_was_never_imported(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0070")
        connection.execute(text("INSERT INTO switched_off_providers (provider) VALUES ('openai')"))
        command.upgrade(config, "head")

    async with empty_schema.begin() as connection:
        with pytest.raises(RuntimeError, match="start the wiki once on revision 0070"):
            await connection.run_sync(migrate)
