"""Attachments, tested through the interface: add, of_page, signed_link, read, delete.

Each test gets one `Attachments` over one database session, as a request does,
with a real search index (fake extractor, embeddings and storage) and a
`Deferred` in place of FastAPI's background tasks. Nothing here goes through
HTTP; the fixtures are in tests/conftest.py.
"""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from course_work.models import Page
from course_work.schemas import AttachmentPublic
from course_work.services.attachments import (
    AttachmentNotFound,
    Attachments,
    ContentMismatch,
    InvalidExpiry,
    PageNotFound,
    StorageFailed,
    TooLarge,
    UnsupportedType,
)
from tests.fakes import FakeStorageService
from tests.wiki import Wiki, add_hub, warnings_naming

MB = 1024 * 1024


def no_storage():
    """Stands in for the storage lookup where Supabase is not configured."""
    raise ValueError("WIKI_SUPABASE_URL and WIKI_SUPABASE_KEY must be set")


PDF = b"%PDF-1.4\n%a pdf, by its first bytes"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


# ---------- add ----------


async def test_an_added_attachment_belongs_to_the_page_and_its_bytes_can_be_read(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    added = await wiki.attachments.add(
        wiki.hub_id, page.id, wiki.author, "notes.txt", "text/plain", b"oolong|sencha"
    )

    assert (added.filename, added.content_type, added.file_size) == ("notes.txt", "text/plain", 13)
    assert added.created_by_id == wiki.author.id
    assert [a.id for a in await wiki.attachments.of_page(wiki.hub_id, page.id)] == [added.id]
    download = await wiki.attachments.read(wiki.hub_id, page.id, added.id)
    assert (download.filename, download.content_type, download.data) == (
        "notes.txt",
        "text/plain",
        b"oolong|sencha",
    )


async def test_the_text_of_an_added_attachment_is_found_by_search(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "notes.txt", "text/plain", b"oolong")

    assert "oolong" in await wiki.found("oolong")


async def test_the_content_type_is_stored_bare_and_lower_case(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    added = await wiki.attachments.add(
        wiki.hub_id, page.id, wiki.author, "notes.txt", "Text/Plain; charset=utf-8", b"oolong"
    )

    assert added.content_type == "text/plain"


@pytest.mark.parametrize(
    "content_type", ["application/x-msdownload", "image/svg+xml", "text/html", "", None]
)
async def test_an_attachment_type_the_wiki_does_not_accept_is_refused(wiki: Wiki, content_type):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    with pytest.raises(UnsupportedType) as refusal:
        await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "thing", content_type, b"bytes")

    assert "Allowed types: images (png, jpeg, gif, webp)" in str(refusal.value)
    assert await wiki.attachments.of_page(wiki.hub_id, page.id) == []
    assert wiki.storage.paths == []


@pytest.mark.parametrize("data", [PDF, b"plain text, no signature at all"])
async def test_bytes_that_are_not_of_the_declared_attachment_type_are_refused(wiki: Wiki, data):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    with pytest.raises(ContentMismatch):
        await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "pic.png", "image/png", data)

    assert await wiki.attachments.of_page(wiki.hub_id, page.id) == []
    assert wiki.storage.paths == []


async def test_an_image_may_hold_10_mb_and_a_document_50(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    async def add(filename: str, content_type: str, signature: bytes, size: int):
        data = signature + b"\x00" * (size - len(signature))
        return await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, filename, content_type, data)

    assert (await add("pic.png", "image/png", PNG, 10 * MB)).file_size == 10 * MB
    with pytest.raises(TooLarge) as refusal:
        await add("pic.png", "image/png", PNG, 10 * MB + 1)
    assert "Maximum size for this file type is 10 MB" in str(refusal.value)

    assert (await add("scan.pdf", "application/pdf", PDF, 10 * MB + 1)).file_size == 10 * MB + 1
    with pytest.raises(TooLarge) as refusal:
        await add("scan.pdf", "application/pdf", PDF, 50 * MB + 1)
    assert "Maximum size for this file type is 50 MB" in str(refusal.value)

    assert len(await wiki.attachments.of_page(wiki.hub_id, page.id)) == 2


@pytest.mark.parametrize(
    "given, kept",
    [
        ("evil%2Ftraversal.txt", "evil_2Ftraversal.txt"),  # "%2F" would decode to "/" in storage
        ("../../etc/passwd", "passwd"),
        ("tab\there\x00.txt", "tabhere.txt"),
        ("x" * 300 + ".txt", "x" * 255),
        ("..", "unnamed_file"),
        ("", "unnamed_file"),
        (None, "unnamed_file"),
    ],
)
async def test_a_filename_is_kept_without_path_control_characters_or_percent_signs(
    wiki: Wiki, given, kept
):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, given, "text/plain", b"x")

    assert added.filename == kept


async def test_adding_to_a_page_that_is_not_in_the_hub_is_refused(wiki: Wiki):
    other_hub = await add_hub(wiki)
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    with pytest.raises(PageNotFound):
        await wiki.attachments.add(other_hub, page.id, wiki.author, "a.txt", "text/plain", b"x")
    with pytest.raises(PageNotFound):
        await wiki.attachments.add(wiki.hub_id, uuid.uuid4(), wiki.author, "a.txt", "text/plain", b"x")

    assert wiki.storage.paths == []


async def test_nothing_is_added_when_storage_cannot_take_the_bytes(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    await wiki.deferred.run()
    wiki.storage.fail_uploads = True

    with pytest.raises(StorageFailed):
        await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")

    assert await wiki.attachments.of_page(wiki.hub_id, page.id) == []
    assert wiki.deferred.pending == 0


async def test_no_bytes_stay_behind_when_the_page_is_deleted_while_they_upload(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    await wiki.deferred.run()
    # Read now: the failed write below leaves the session's objects stale.
    hub_id, page_id = wiki.hub_id, page.id

    class DeletesThePageDuringUpload(FakeStorageService):
        async def upload_file(self, path: str, content: bytes, content_type: str) -> str:
            await super().upload_file(path, content, content_type)
            async with wiki.sessions() as elsewhere:
                await elsewhere.execute(delete(Page).where(Page.id == page_id))
                await elsewhere.commit()
            return path

    storage = DeletesThePageDuringUpload()
    attachments = Attachments(
        wiki.session, search_index=wiki.search_index, storage=lambda: storage, defer=wiki.deferred
    )

    # The row cannot be written, which is a failure rather than a refusal.
    with pytest.raises(IntegrityError):
        await attachments.add(hub_id, page_id, wiki.author, "a.txt", "text/plain", b"x")

    assert storage.paths == []
    assert wiki.deferred.pending == 0
    # The session is still good for the next operation.
    with pytest.raises(PageNotFound):
        await attachments.of_page(hub_id, page_id)


# ---------- what the client is told about an attachment ----------


@pytest.mark.parametrize(
    "content_type, shown_as_image",
    [
        ("image/png", True),
        ("application/pdf", False),
        ("text/plain", False),
        # Stored while SVG was still accepted; it was an image then and stays one.
        ("image/svg+xml", True),
    ],
)
def test_an_attachment_is_presented_as_an_image_by_its_attachment_type(content_type, shown_as_image):
    now = datetime.now(UTC)
    public = AttachmentPublic(
        id=uuid.uuid4(),
        page_id=uuid.uuid4(),
        filename="thing",
        content_type=content_type,
        file_size=1,
        created_by_id=None,
        created_at=now,
        updated_at=now,
    )

    assert public.is_image is shown_as_image


# ---------- of_page ----------


async def test_a_page_lists_its_own_attachments_only(wiki: Wiki):
    tea = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    coffee = await wiki.pages.create(wiki.hub_id, wiki.author, "Coffee")
    oolong = await wiki.attachments.add(wiki.hub_id, tea.id, wiki.author, "oolong.txt", "text/plain", b"x")
    sencha = await wiki.attachments.add(wiki.hub_id, tea.id, wiki.author, "sencha.txt", "text/plain", b"x")
    await wiki.attachments.add(wiki.hub_id, coffee.id, wiki.author, "arabica.txt", "text/plain", b"x")

    listed = await wiki.attachments.of_page(wiki.hub_id, tea.id)

    assert {a.id for a in listed} == {oolong.id, sencha.id}
    with pytest.raises(PageNotFound):
        await wiki.attachments.of_page(await add_hub(wiki), tea.id)


# ---------- signed_link ----------


async def test_a_signed_link_is_made_for_the_time_asked_and_for_15_minutes_otherwise(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    first = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")
    second = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "b.txt", "text/plain", b"x")

    by_default = await wiki.attachments.signed_link(wiki.hub_id, page.id, first.id)
    for_a_minute = await wiki.attachments.signed_link(wiki.hub_id, page.id, first.id, expires_in=60)
    for_an_hour = await wiki.attachments.signed_link(wiki.hub_id, page.id, second.id, expires_in=3600)

    assert by_default.startswith("http://fake-supabase.test/download/")
    assert by_default.endswith("expires_in=900")
    assert for_a_minute.endswith("expires_in=60")
    assert for_an_hour.endswith("expires_in=3600")
    assert by_default.split("?")[0] == for_a_minute.split("?")[0] != for_an_hour.split("?")[0]


@pytest.mark.parametrize("expires_in", [59, 3601, 0, -900])
async def test_a_signed_link_lasts_no_less_than_a_minute_and_no_more_than_an_hour(wiki: Wiki, expires_in):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")

    with pytest.raises(InvalidExpiry) as refusal:
        await wiki.attachments.signed_link(wiki.hub_id, page.id, added.id, expires_in=expires_in)

    assert str(refusal.value) == "expires_in must be between 60 and 3600 seconds"


async def test_a_signed_link_is_refused_when_storage_cannot_sign(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")
    wiki.storage.fail_signing = True

    with pytest.raises(StorageFailed):
        await wiki.attachments.signed_link(wiki.hub_id, page.id, added.id)


# ---------- read ----------


async def test_reading_is_refused_when_storage_cannot_give_the_bytes(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")
    wiki.storage.fail_downloads = True

    with pytest.raises(StorageFailed) as refusal:
        await wiki.attachments.read(wiki.hub_id, page.id, added.id)

    assert str(refusal.value) == "Failed to retrieve file from storage"


async def test_where_no_storage_is_configured_adding_reading_and_signing_are_refused(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")
    unconfigured = Attachments(
        wiki.session, search_index=wiki.search_index, storage=no_storage, defer=wiki.deferred
    )

    with pytest.raises(StorageFailed):
        await unconfigured.add(wiki.hub_id, page.id, wiki.author, "b.txt", "text/plain", b"x")
    with pytest.raises(StorageFailed):
        await unconfigured.read(wiki.hub_id, page.id, added.id)
    with pytest.raises(StorageFailed):
        await unconfigured.signed_link(wiki.hub_id, page.id, added.id)

    assert [a.id for a in await unconfigured.of_page(wiki.hub_id, page.id)] == [added.id]


# ---------- an attachment belongs to one page ----------


@pytest.mark.parametrize("operation", ["signed_link", "read", "delete"])
async def test_an_attachment_is_found_only_on_its_own_page_in_its_own_hub(wiki: Wiki, operation):
    tea = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    coffee = await wiki.pages.create(wiki.hub_id, wiki.author, "Coffee")
    added = await wiki.attachments.add(wiki.hub_id, tea.id, wiki.author, "a.txt", "text/plain", b"x")
    other_hub = await add_hub(wiki)
    operate = getattr(wiki.attachments, operation)

    with pytest.raises(AttachmentNotFound):
        await operate(wiki.hub_id, coffee.id, added.id)
    with pytest.raises(AttachmentNotFound):
        await operate(wiki.hub_id, tea.id, uuid.uuid4())
    with pytest.raises(PageNotFound):
        await operate(other_hub, tea.id, added.id)

    assert (await wiki.attachments.read(wiki.hub_id, tea.id, added.id)).data == b"x"


# ---------- delete ----------


async def test_a_deleted_attachment_is_gone_at_once_and_its_bytes_and_passages_soon_after(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    doomed = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"oolong")
    kept = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "b.txt", "text/plain", b"sencha")
    doomed_path, kept_path = doomed.storage_path, kept.storage_path
    assert "oolong" in await wiki.found("oolong")

    await wiki.attachments.delete(wiki.hub_id, page.id, doomed.id)

    # The row goes first: the attachment is already gone while its bytes still wait to be erased.
    with pytest.raises(AttachmentNotFound):
        await wiki.attachments.read(wiki.hub_id, page.id, doomed.id)
    assert [a.id for a in await wiki.attachments.of_page(wiki.hub_id, page.id)] == [kept.id]
    assert wiki.storage.has(doomed_path)

    assert await wiki.found("oolong") == ["sencha"]
    assert wiki.storage.paths == [kept_path]


async def test_an_attachment_is_deleted_even_when_storage_cannot_erase_its_bytes(wiki: Wiki, caplog):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"oolong")
    path = added.storage_path
    await wiki.deferred.run()
    wiki.storage.fail_deletes = True

    await wiki.attachments.delete(wiki.hub_id, page.id, added.id)

    assert await wiki.found("oolong") == []
    assert await wiki.attachments.of_page(wiki.hub_id, page.id) == []
    # The bytes left behind are named in a warning, so they can be erased by hand.
    assert len(warnings_naming(caplog, path)) == 1


async def test_an_attachment_is_deleted_even_where_no_storage_is_configured(wiki: Wiki, caplog):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")
    path = added.storage_path
    unconfigured = Attachments(
        wiki.session, search_index=wiki.search_index, storage=no_storage, defer=wiki.deferred
    )

    await unconfigured.delete(wiki.hub_id, page.id, added.id)
    await wiki.deferred.run()

    assert await unconfigured.of_page(wiki.hub_id, page.id) == []
    assert len(warnings_naming(caplog, path)) == 1
