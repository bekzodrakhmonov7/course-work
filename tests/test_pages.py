"""Pages, tested through the interface: create, save, move, restore, delete, get, of_hub, versions.

Each test gets one `Pages` over one database session, as a request does, with
a real search index (fake extractor, embeddings and storage) and a `Deferred`
in place of FastAPI's background tasks. Nothing here goes through HTTP; the
fixtures are in tests/conftest.py.
"""

import uuid

import pytest

from course_work.bootstrap import bootstrap_starter_hub
from course_work.services.pages import (
    AlreadyLatest,
    InvalidMove,
    PageNotFound,
    Pages,
    ParentNotFound,
    VersionNotFound,
)
from tests.wiki import Wiki, add_hub, add_user, warnings_naming


async def attach(wiki: Wiki, page_id: uuid.UUID, data: bytes = b"bytes", filename: str = "notes.txt") -> str:
    """Add an attachment to the page; returns where its bytes are in storage."""
    added = await wiki.attachments.add(wiki.hub_id, page_id, wiki.author, filename, "text/plain", data)
    return added.storage_path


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


async def delete(wiki: Wiki, page_id: uuid.UUID) -> None:
    await wiki.pages.delete(wiki.hub_id, page_id, wiki.author, by_hub_administrator=True)


async def test_a_deleted_page_is_out_of_view_and_out_of_search(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Doomed", "tea ceremony")
    kept = await wiki.pages.create(wiki.hub_id, wiki.author, "Kept", "coffee roasting")
    await wiki.deferred.run()

    await delete(wiki, page.id)

    with pytest.raises(PageNotFound):
        await wiki.pages.get(wiki.hub_id, page.id)
    with pytest.raises(PageNotFound):
        await wiki.pages.versions(wiki.hub_id, page.id)
    assert [p.id for p in await wiki.pages.of_hub(wiki.hub_id)] == [kept.id]
    assert await wiki.found("tea ceremony") == ["coffee roasting"]


async def test_deleting_a_page_takes_its_child_pages_out_of_view_and_erases_nothing(wiki: Wiki):
    top = await wiki.pages.create(wiki.hub_id, wiki.author, "Top")
    child = await wiki.pages.create(wiki.hub_id, wiki.author, "Child", parent_id=top.id)
    grandchild = await wiki.pages.create(wiki.hub_id, wiki.author, "Grandchild", parent_id=child.id)
    sibling = await wiki.pages.create(wiki.hub_id, wiki.author, "Sibling")
    of_child = await attach(wiki, child.id)
    of_grandchild = await attach(wiki, grandchild.id)
    await wiki.deferred.run()

    await delete(wiki, top.id)

    # Nothing is left to do after the response: the bytes and passages stay.
    assert wiki.deferred.pending == 0
    assert [p.id for p in await wiki.pages.of_hub(wiki.hub_id)] == [sibling.id]
    assert wiki.storage.has(of_child) and wiki.storage.has(of_grandchild)


async def test_deleting_a_missing_or_deleted_page_is_refused(wiki: Wiki):
    other_hub = await add_hub(wiki)
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Here")
    gone = await wiki.pages.create(wiki.hub_id, wiki.author, "Gone")
    await delete(wiki, gone.id)

    with pytest.raises(PageNotFound):
        await wiki.pages.delete(other_hub, page.id, wiki.author, by_hub_administrator=True)
    for missing in (uuid.uuid4(), gone.id):
        with pytest.raises(PageNotFound):
            await delete(wiki, missing)
    assert (await wiki.pages.get(wiki.hub_id, page.id)).title == "Here"


# ---------- erasing a page past its time ----------


async def test_a_deletion_stands_even_when_storage_cannot_erase_the_bytes_of_a_page_it_erased(wiki: Wiki, caplog):
    past_its_time = await wiki.pages.create(wiki.hub_id, wiki.author, "Past its time")
    path = await attach(wiki, past_its_time.id)
    await delete(wiki, past_its_time.id)
    wiki.clock.pass_(days=30)
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Deleted now")
    wiki.storage.fail_deletes = True

    await delete(wiki, page.id)
    await wiki.deferred.run()

    assert [entry.page.id for entry in await wiki.pages.deleted(wiki.hub_id, lambda _: True)] == [page.id]
    # The bytes left behind are named in a warning, so they can be erased by hand.
    assert wiki.storage.has(path)
    assert len(warnings_naming(caplog, path)) == 1


async def test_the_bytes_of_an_erased_page_are_erased_even_when_the_search_index_breaks(wiki: Wiki):
    class BrokenSearchIndex:
        async def sync_page(self, page_id):
            raise RuntimeError("the database went away")

    past_its_time = await wiki.pages.create(wiki.hub_id, wiki.author, "Past its time")
    path = await attach(wiki, past_its_time.id)
    await delete(wiki, past_its_time.id)
    await wiki.deferred.run()
    wiki.clock.pass_(days=30)
    pages = Pages(
        wiki.session,
        search_index=BrokenSearchIndex(),
        attachments=wiki.attachments,
        defer=wiki.deferred,
        now=wiki.clock,
    )

    await pages.deleted(wiki.hub_id, lambda _: True)
    # Deferred work stops at the first error, as FastAPI's background tasks do.
    with pytest.raises(RuntimeError):
        await wiki.deferred.run()

    assert not wiki.storage.has(path)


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
