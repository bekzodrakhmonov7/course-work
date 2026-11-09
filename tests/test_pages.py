"""Pages, tested through the interface: create, save, move, restore, delete, get, of_hub, versions.

Each test gets one `Pages` over one database session, as a request does, with
a real search index (fake extractor, embeddings and storage) and a `Deferred`
in place of FastAPI's background tasks. Nothing here goes through HTTP.

Every test runs on in-memory SQLite. Set WIKI_TEST_DATABASE_URL to a Postgres
database with the pgvector extension available to run them there as well (see
tests/test_search_index.py); each run works in a throwaway schema.
"""

import os
import uuid
from dataclasses import dataclass

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

os.environ.setdefault("WIKI_JWT_SECRET_KEY", "a" * 64)

from course_work.bootstrap import bootstrap_starter_hub
from course_work.database import Base
from course_work.models import Attachment, Hub, User
from course_work.services.pages import (
    AlreadyLatest,
    InvalidMove,
    PageNotFound,
    Pages,
    ParentNotFound,
    VersionNotFound,
)
from course_work.services.search_index import SearchIndex
from tests.fakes import Deferred, FakeStorageService, make_search_index


@dataclass
class Wiki:
    """One hub, one user, and the `Pages` a request by that user would get."""

    pages: Pages
    author: User
    hub_id: uuid.UUID
    storage: FakeStorageService
    deferred: Deferred
    search_index: SearchIndex
    sessions: async_sessionmaker
    session: AsyncSession

    async def found(self, question: str) -> list[str]:
        """Run the deferred work, then return the passage texts a search finds in the hub."""
        await self.deferred.run()
        passages = await self.search_index.search(question, [self.hub_id])
        return [passage.text for passage in passages]


@pytest.fixture(params=["sqlite", "postgres"])
async def sessions(request):
    if request.param == "sqlite":
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        # Deleting a page relies on ON DELETE CASCADE, which SQLite applies only when asked.
        @event.listens_for(engine.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
        await engine.dispose()
        return

    url = os.environ.get("WIKI_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set WIKI_TEST_DATABASE_URL to run against Postgres with pgvector")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    schema = f"pages_test_{uuid.uuid4().hex[:12]}"
    admin = create_async_engine(url)
    async with admin.begin() as connection:
        await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": f"{schema},public,extensions"}}
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


@pytest.fixture
async def wiki(sessions):
    storage = FakeStorageService()
    deferred = Deferred()
    search_index = make_search_index(sessions, storage=storage)
    async with sessions() as session:
        author = User(email="author@example.com", password_hash="x", full_name="Author")
        hub = Hub(name="Hub")
        session.add_all([author, hub])
        await session.commit()
        yield Wiki(
            pages=Pages(session, search_index=search_index, storage=lambda: storage, defer=deferred),
            author=author,
            hub_id=hub.id,
            storage=storage,
            deferred=deferred,
            search_index=search_index,
            sessions=sessions,
            session=session,
        )


async def attach(wiki: Wiki, page_id: uuid.UUID, data: bytes = b"bytes", filename: str = "notes.txt") -> str:
    """Give the page an attachment the way an upload leaves it: bytes in storage, a row in the database."""
    attachment_id = uuid.uuid4()
    path = f"{wiki.hub_id}/{page_id}/{attachment_id}/{filename}"
    await wiki.storage.upload_file(path, data, "text/plain")
    async with wiki.sessions() as session:
        session.add(
            Attachment(
                id=attachment_id,
                page_id=page_id,
                filename=filename,
                content_type="text/plain",
                file_size=len(data),
                storage_path=path,
            )
        )
        await session.commit()
    return path


async def add_hub(wiki: Wiki, name: str = "Other hub") -> uuid.UUID:
    async with wiki.sessions() as session:
        hub = Hub(name=name)
        session.add(hub)
        await session.commit()
        return hub.id


async def add_user(wiki: Wiki, email: str) -> User:
    async with wiki.sessions() as session:
        user = User(email=email, password_hash="x", full_name=email.split("@")[0])
        session.add(user)
        await session.commit()
        return user


# ---------- create ----------


async def test_a_new_page_has_one_version_and_it_is_the_latest(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Intro", "<p>hello</p>")

    assert (page.title, page.content) == ("Intro", "<p>hello</p>")
    assert page.created_by.id == wiki.author.id
    assert page.latest_version_number == 1
    versions = await wiki.pages.versions(wiki.hub_id, page.id)
    assert [(v.version_number, v.title, v.content, v.is_latest) for v in versions] == [
        (1, "Intro", "<p>hello</p>", True)
    ]


async def test_content_is_stored_reduced_to_the_content_schema(wiki: Wiki):
    page = await wiki.pages.create(
        wiki.hub_id,
        wiki.author,
        "Unsafe",
        '<p onclick="steal()">hi</p><script>alert(1)</script><iframe src="https://evil.test"></iframe>',
    )

    assert page.content == "<p>hi</p>"


async def test_links_keep_safe_addresses_and_lose_script_ones(wiki: Wiki):
    page = await wiki.pages.create(
        wiki.hub_id,
        wiki.author,
        "Links",
        '<p><a href="https://example.com" target="_blank">web</a>'
        '<a href="attachment://7b0c">file</a>'
        '<a href="javascript:alert(1)">bad</a></p>',
    )

    assert page.content == (
        '<p><a href="https://example.com" rel="noopener noreferrer">web</a>'
        '<a href="attachment://7b0c" rel="noopener noreferrer">file</a>'
        '<a rel="noopener noreferrer">bad</a></p>'
    )


async def test_a_new_page_becomes_findable(wiki: Wiki):
    await wiki.pages.create(wiki.hub_id, wiki.author, "Intro", "tea ceremony")

    assert await wiki.found("tea ceremony") == ["tea ceremony"]


async def test_a_page_can_be_created_as_a_child_page(wiki: Wiki):
    parent = await wiki.pages.create(wiki.hub_id, wiki.author, "Parent")
    child = await wiki.pages.create(wiki.hub_id, wiki.author, "Child", parent_id=parent.id)

    assert child.parent_id == parent.id


async def test_a_child_page_needs_a_parent_page_in_the_same_hub(wiki: Wiki):
    other_hub = await add_hub(wiki)
    elsewhere = await wiki.pages.create(other_hub, wiki.author, "Elsewhere")

    with pytest.raises(ParentNotFound):
        await wiki.pages.create(wiki.hub_id, wiki.author, "Child", parent_id=elsewhere.id)
    with pytest.raises(ParentNotFound):
        await wiki.pages.create(wiki.hub_id, wiki.author, "Child", parent_id=uuid.uuid4())
    assert await wiki.pages.of_hub(wiki.hub_id) == []


async def test_a_page_is_found_only_in_its_own_hub(wiki: Wiki):
    other_hub = await add_hub(wiki)
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Here")

    assert (await wiki.pages.get(wiki.hub_id, page.id)).title == "Here"
    with pytest.raises(PageNotFound):
        await wiki.pages.get(other_hub, page.id)
    with pytest.raises(PageNotFound):
        await wiki.pages.versions(other_hub, page.id)


# ---------- save ----------


async def test_a_save_that_changes_the_text_adds_a_version(wiki: Wiki):
    editor = await add_user(wiki, "editor@example.com")
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Draft", "first")

    saved = await wiki.pages.save(wiki.hub_id, page.id, editor, title="Final", content="second")

    assert (saved.title, saved.content, saved.latest_version_number) == ("Final", "second", 2)
    assert saved.created_by.id == wiki.author.id
    assert saved.updated_by.id == editor.id
    versions = await wiki.pages.versions(wiki.hub_id, page.id)
    assert [(v.version_number, v.title, v.content, v.is_latest) for v in versions] == [
        (2, "Final", "second", True),
        (1, "Draft", "first", False),
    ]
    assert versions[0].created_by.id == editor.id


async def test_a_save_may_change_the_title_or_the_content_alone(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Title", "content")

    await wiki.pages.save(wiki.hub_id, page.id, wiki.author, title="New title")
    saved = await wiki.pages.save(wiki.hub_id, page.id, wiki.author, content="new content")

    assert (saved.title, saved.content, saved.latest_version_number) == ("New title", "new content", 3)


async def test_a_save_that_changes_nothing_writes_nothing(wiki: Wiki):
    editor = await add_user(wiki, "editor@example.com")
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Same", "<p>same</p>")
    await wiki.deferred.run()

    saved = await wiki.pages.save(wiki.hub_id, page.id, editor, title="Same", content="<p>same</p>")

    assert saved.latest_version_number == 1
    assert saved.updated_by.id == wiki.author.id
    assert len(await wiki.pages.versions(wiki.hub_id, page.id)) == 1
    assert wiki.deferred.pending == 0


async def test_saving_a_page_with_a_link_unchanged_adds_no_version(wiki: Wiki):
    # The editor writes links without rel; the stored content has it.
    from_editor = '<p>see <a href="https://example.com">the docs</a></p>'
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Linked", from_editor)

    saved = await wiki.pages.save(wiki.hub_id, page.id, wiki.author, title="Linked", content=from_editor)

    assert saved.latest_version_number == 1
    assert len(await wiki.pages.versions(wiki.hub_id, page.id)) == 1


async def test_a_saved_page_is_found_by_its_new_text_only(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Notes", "tea ceremony")
    await wiki.deferred.run()

    await wiki.pages.save(wiki.hub_id, page.id, wiki.author, content="coffee roasting")

    assert await wiki.found("coffee roasting") == ["coffee roasting"]


async def test_saved_content_is_reduced_to_the_content_schema(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Notes", "<p>hi</p>")

    saved = await wiki.pages.save(
        wiki.hub_id, page.id, wiki.author, content="<p>hi</p><script>alert(1)</script>"
    )

    assert saved.content == "<p>hi</p>"
    assert saved.latest_version_number == 1


async def test_saving_a_missing_page_is_refused(wiki: Wiki):
    with pytest.raises(PageNotFound):
        await wiki.pages.save(wiki.hub_id, uuid.uuid4(), wiki.author, title="Ghost")


# ---------- move ----------


async def test_moving_a_page_changes_its_parent_and_nothing_else(wiki: Wiki):
    shelf = await wiki.pages.create(wiki.hub_id, wiki.author, "Shelf")
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Book", "text")
    await wiki.deferred.run()

    moved = await wiki.pages.move(wiki.hub_id, page.id, shelf.id)

    assert moved.parent_id == shelf.id
    assert (moved.title, moved.content, moved.latest_version_number) == ("Book", "text", 1)
    assert len(await wiki.pages.versions(wiki.hub_id, page.id)) == 1
    assert wiki.deferred.pending == 0


async def test_moving_a_page_to_where_it_already_is_changes_nothing(wiki: Wiki):
    parent = await wiki.pages.create(wiki.hub_id, wiki.author, "Parent")
    child = await wiki.pages.create(wiki.hub_id, wiki.author, "Child", parent_id=parent.id)

    moved = await wiki.pages.move(wiki.hub_id, child.id, parent.id)

    assert (moved.parent_id, moved.latest_version_number) == (parent.id, 1)
    assert moved.updated_at == child.updated_at


async def test_a_child_page_can_be_moved_to_the_top_of_the_hub(wiki: Wiki):
    parent = await wiki.pages.create(wiki.hub_id, wiki.author, "Parent")
    child = await wiki.pages.create(wiki.hub_id, wiki.author, "Child", parent_id=parent.id)

    moved = await wiki.pages.move(wiki.hub_id, child.id, None)

    assert moved.parent_id is None
    assert (await wiki.pages.get(wiki.hub_id, child.id)).parent_id is None


async def test_a_page_cannot_be_moved_under_itself_or_its_own_child_pages(wiki: Wiki):
    top = await wiki.pages.create(wiki.hub_id, wiki.author, "Top")
    middle = await wiki.pages.create(wiki.hub_id, wiki.author, "Middle", parent_id=top.id)
    bottom = await wiki.pages.create(wiki.hub_id, wiki.author, "Bottom", parent_id=middle.id)

    with pytest.raises(InvalidMove, match="A page cannot be its own parent"):
        await wiki.pages.move(wiki.hub_id, top.id, top.id)
    with pytest.raises(InvalidMove, match="Cannot set a descendant page as parent"):
        await wiki.pages.move(wiki.hub_id, top.id, middle.id)
    with pytest.raises(InvalidMove, match="Cannot set a descendant page as parent"):
        await wiki.pages.move(wiki.hub_id, top.id, bottom.id)
    assert (await wiki.pages.get(wiki.hub_id, top.id)).parent_id is None


async def test_a_page_cannot_be_moved_under_a_page_of_another_hub(wiki: Wiki):
    other_hub = await add_hub(wiki)
    elsewhere = await wiki.pages.create(other_hub, wiki.author, "Elsewhere")
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Here")

    with pytest.raises(ParentNotFound):
        await wiki.pages.move(wiki.hub_id, page.id, elsewhere.id)
    with pytest.raises(PageNotFound):
        await wiki.pages.move(wiki.hub_id, uuid.uuid4(), page.id)
    assert (await wiki.pages.get(wiki.hub_id, page.id)).parent_id is None


# ---------- restore ----------


async def test_restoring_a_version_adds_a_new_latest_version_with_its_text(wiki: Wiki):
    editor = await add_user(wiki, "editor@example.com")
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Old title", "old text")
    await wiki.pages.save(wiki.hub_id, page.id, wiki.author, title="New title", content="new text")
    first = (await wiki.pages.versions(wiki.hub_id, page.id))[-1]

    restored = await wiki.pages.restore(wiki.hub_id, page.id, first.id, editor)

    assert (restored.title, restored.content, restored.latest_version_number) == ("Old title", "old text", 3)
    assert restored.updated_by.id == editor.id
    versions = await wiki.pages.versions(wiki.hub_id, page.id)
    assert [(v.version_number, v.title, v.content, v.is_latest) for v in versions] == [
        (3, "Old title", "old text", True),
        (2, "New title", "new text", False),
        (1, "Old title", "old text", False),
    ]
    assert await wiki.found("old text") == ["old text"]


async def test_restoring_an_older_version_with_the_current_text_still_adds_a_version(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Title", "A")
    await wiki.pages.save(wiki.hub_id, page.id, wiki.author, content="B")
    await wiki.pages.save(wiki.hub_id, page.id, wiki.author, content="A")
    first = (await wiki.pages.versions(wiki.hub_id, page.id))[-1]

    restored = await wiki.pages.restore(wiki.hub_id, page.id, first.id, wiki.author)

    assert (restored.content, restored.latest_version_number) == ("A", 4)


async def test_the_latest_version_cannot_be_restored(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Title", "text")
    await wiki.pages.save(wiki.hub_id, page.id, wiki.author, content="edited")
    latest = (await wiki.pages.versions(wiki.hub_id, page.id))[0]

    with pytest.raises(AlreadyLatest):
        await wiki.pages.restore(wiki.hub_id, page.id, latest.id, wiki.author)
    assert len(await wiki.pages.versions(wiki.hub_id, page.id)) == 2


async def test_only_a_version_of_the_page_itself_can_be_restored(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Mine", "mine")
    await wiki.pages.save(wiki.hub_id, page.id, wiki.author, content="mine, edited")
    other = await wiki.pages.create(wiki.hub_id, wiki.author, "Other", "other")
    await wiki.pages.save(wiki.hub_id, other.id, wiki.author, content="other, edited")
    of_other = (await wiki.pages.versions(wiki.hub_id, other.id))[-1]

    with pytest.raises(VersionNotFound):
        await wiki.pages.restore(wiki.hub_id, page.id, of_other.id, wiki.author)
    with pytest.raises(VersionNotFound):
        await wiki.pages.restore(wiki.hub_id, page.id, uuid.uuid4(), wiki.author)
    with pytest.raises(PageNotFound):
        await wiki.pages.restore(wiki.hub_id, uuid.uuid4(), of_other.id, wiki.author)
    assert (await wiki.pages.get(wiki.hub_id, page.id)).content == "mine, edited"


# ---------- delete ----------


async def test_a_deleted_page_is_gone_with_its_versions_and_from_the_search_index(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Doomed", "tea ceremony")
    kept = await wiki.pages.create(wiki.hub_id, wiki.author, "Kept", "coffee roasting")
    await wiki.deferred.run()

    await wiki.pages.delete(wiki.hub_id, page.id)

    with pytest.raises(PageNotFound):
        await wiki.pages.get(wiki.hub_id, page.id)
    with pytest.raises(PageNotFound):
        await wiki.pages.versions(wiki.hub_id, page.id)
    assert [p.id for p in await wiki.pages.of_hub(wiki.hub_id)] == [kept.id]
    assert await wiki.found("tea ceremony") == ["coffee roasting"]


async def test_deleting_a_page_with_attachments_removes_the_page_then_their_bytes(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "With attachments")
    first = await attach(wiki, page.id, filename="a.txt")
    second = await attach(wiki, page.id, filename="b.txt")

    await wiki.pages.delete(wiki.hub_id, page.id)

    # The rows go first: the page is already gone while the bytes still wait to be erased.
    with pytest.raises(PageNotFound):
        await wiki.pages.get(wiki.hub_id, page.id)
    assert wiki.storage.has(first) and wiki.storage.has(second)
    await wiki.deferred.run()
    assert not wiki.storage.has(first) and not wiki.storage.has(second)


async def test_deleting_a_page_deletes_its_child_pages_and_their_attachment_bytes(wiki: Wiki):
    top = await wiki.pages.create(wiki.hub_id, wiki.author, "Top")
    child = await wiki.pages.create(wiki.hub_id, wiki.author, "Child", parent_id=top.id)
    grandchild = await wiki.pages.create(wiki.hub_id, wiki.author, "Grandchild", parent_id=child.id)
    sibling = await wiki.pages.create(wiki.hub_id, wiki.author, "Sibling")
    of_child = await attach(wiki, child.id)
    of_grandchild = await attach(wiki, grandchild.id)
    of_sibling = await attach(wiki, sibling.id)

    await wiki.pages.delete(wiki.hub_id, top.id)
    await wiki.deferred.run()

    assert [p.id for p in await wiki.pages.of_hub(wiki.hub_id)] == [sibling.id]
    assert not wiki.storage.has(of_child) and not wiki.storage.has(of_grandchild)
    assert wiki.storage.has(of_sibling)


def warnings_naming(caplog, path: str) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelname == "WARNING" and path in record.getMessage()
    ]


async def test_a_page_is_deleted_even_when_storage_cannot_erase_its_bytes(wiki: Wiki, caplog):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "With attachments")
    path = await attach(wiki, page.id)
    wiki.storage.fail_deletes = True

    await wiki.pages.delete(wiki.hub_id, page.id)
    await wiki.deferred.run()

    with pytest.raises(PageNotFound):
        await wiki.pages.get(wiki.hub_id, page.id)
    # The bytes left behind are named in a warning, so they can be erased by hand.
    assert len(warnings_naming(caplog, path)) == 1


async def test_a_page_is_deleted_even_where_no_storage_is_configured(wiki: Wiki, caplog):
    def no_storage():
        raise ValueError("WIKI_SUPABASE_URL and WIKI_SUPABASE_KEY must be set")

    pages = Pages(
        wiki.session, search_index=wiki.search_index, storage=no_storage, defer=wiki.deferred
    )
    page = await pages.create(wiki.hub_id, wiki.author, "With attachments")
    path = await attach(wiki, page.id)

    await pages.delete(wiki.hub_id, page.id)
    await wiki.deferred.run()

    with pytest.raises(PageNotFound):
        await pages.get(wiki.hub_id, page.id)
    assert len(warnings_naming(caplog, path)) == 1


async def test_attachment_bytes_are_erased_even_when_the_search_index_breaks(wiki: Wiki):
    class BrokenSearchIndex:
        async def sync_page(self, page_id):
            raise RuntimeError("the database went away")

    page = await wiki.pages.create(wiki.hub_id, wiki.author, "With attachments")
    path = await attach(wiki, page.id)
    await wiki.deferred.run()
    pages = Pages(
        wiki.session, search_index=BrokenSearchIndex(), storage=lambda: wiki.storage, defer=wiki.deferred
    )

    await pages.delete(wiki.hub_id, page.id)
    # Deferred work stops at the first error, as FastAPI's background tasks do.
    with pytest.raises(RuntimeError):
        await wiki.deferred.run()

    assert not wiki.storage.has(path)


async def test_deleting_a_missing_page_is_refused(wiki: Wiki):
    other_hub = await add_hub(wiki)
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Here")

    with pytest.raises(PageNotFound):
        await wiki.pages.delete(other_hub, page.id)
    with pytest.raises(PageNotFound):
        await wiki.pages.delete(wiki.hub_id, uuid.uuid4())
    assert (await wiki.pages.get(wiki.hub_id, page.id)).title == "Here"


# ---------- the starter page ----------


async def test_the_starter_page_is_created_like_any_other_page(wiki: Wiki):
    page = await bootstrap_starter_hub(wiki.session, wiki.author, wiki.pages)

    assert page.title == "Getting Started"
    assert page.content.startswith("<p>Welcome to the Wiki System!</p>")
    versions = await wiki.pages.versions(page.hub_id, page.id)
    assert [(v.version_number, v.is_latest) for v in versions] == [(1, True)]
    with pytest.raises(AlreadyLatest):
        await wiki.pages.restore(page.hub_id, page.id, versions[0].id, wiki.author)
    await wiki.deferred.run()
    assert await wiki.search_index.search("Welcome to the Wiki System!", [page.hub_id]) != []


async def test_the_starter_hub_is_set_up_only_once(wiki: Wiki):
    first = await bootstrap_starter_hub(wiki.session, wiki.author, wiki.pages)

    assert await bootstrap_starter_hub(wiki.session, wiki.author, wiki.pages) is None
    assert [p.id for p in await wiki.pages.of_hub(first.hub_id)] == [first.id]


async def test_every_listed_page_carries_its_latest_version_number(wiki: Wiki):
    first = await wiki.pages.create(wiki.hub_id, wiki.author, "First", "one")
    await wiki.pages.create(wiki.hub_id, wiki.author, "Second", "two")
    await wiki.pages.save(wiki.hub_id, first.id, wiki.author, content="one, edited")

    listed = await wiki.pages.of_hub(wiki.hub_id)

    assert {page.title: page.latest_version_number for page in listed} == {"First": 2, "Second": 1}
