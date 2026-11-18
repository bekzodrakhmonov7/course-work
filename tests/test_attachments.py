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
    NotAnImage,
    PageNotFound,
    SignedLink,
    SignedLinkRefused,
    StorageFailed,
    TooLarge,
    UnsupportedType,
)
from tests.fakes import FakeStorageService
from tests.wiki import Wiki, add_hub, warnings_naming

MB = 1024 * 1024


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
        ("../../etc/passwd", "passwd"),
        ("50%2Foff.txt", "50%2Foff.txt"),  # the name is never part of a path, so nothing in it is decoded
        ("tab\there\x00.txt", "tabhere.txt"),
        ("x" * 300 + ".txt", "x" * 255),
        ("..", "unnamed_file"),
        ("", "unnamed_file"),
        (None, "unnamed_file"),
    ],
)
async def test_a_filename_is_kept_without_directories_or_control_characters(
    wiki: Wiki, given, kept
):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, given, "text/plain", b"x")

    assert added.filename == kept


async def test_the_bytes_are_kept_under_a_path_of_ids_whatever_the_filename(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")

    added = await wiki.attachments.add(
        wiki.hub_id, page.id, wiki.author, 'CON: what? "tea" <1>.txt', "text/plain", b"x"
    )

    assert added.storage_path == f"{wiki.hub_id}/{page.id}/{added.id}"
    assert wiki.storage.paths == [added.storage_path]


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
        async def upload_file(self, path: str, content: bytes) -> None:
            await super().upload_file(path, content)
            async with wiki.sessions() as elsewhere:
                await elsewhere.execute(delete(Page).where(Page.id == page_id))
                await elsewhere.commit()

    storage = DeletesThePageDuringUpload()
    attachments = Attachments(
        wiki.session,
        search_index=wiki.search_index,
        storage=storage,
        signing_key=b"a signing key for tests",
        defer=wiki.deferred,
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
        # Not an accepted attachment type, so not an image either, whatever its name says.
        ("image/svg+xml", False),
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


# ---------- signed_link, read_signed ----------


async def add_image(wiki: Wiki, page_id: uuid.UUID):
    return await wiki.attachments.add(wiki.hub_id, page_id, wiki.author, "pic.png", "image/png", PNG)


async def test_a_signed_link_fetches_the_image_until_it_expires(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    image = await add_image(wiki, page.id)

    link = await wiki.attachments.signed_link(wiki.hub_id, page.id, image.id, expires_in=60)

    assert (link.attachment_id, link.expires_at) == (image.id, int(wiki.clock.timestamp()) + 60)
    download = await wiki.attachments.read_signed(link)
    assert (download.filename, download.content_type, download.data) == ("pic.png", "image/png", PNG)

    wiki.clock.pass_(seconds=59)
    assert (await wiki.attachments.read_signed(link)).data == PNG
    wiki.clock.pass_(seconds=1)
    with pytest.raises(SignedLinkRefused):
        await wiki.attachments.read_signed(link)


async def test_a_signed_link_lasts_15_minutes_unless_asked_otherwise(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    image = await add_image(wiki, page.id)

    by_default = await wiki.attachments.signed_link(wiki.hub_id, page.id, image.id)
    for_an_hour = await wiki.attachments.signed_link(wiki.hub_id, page.id, image.id, expires_in=3600)

    assert by_default.expires_at == int(wiki.clock.timestamp()) + 900
    assert for_an_hour.expires_at == int(wiki.clock.timestamp()) + 3600
    assert by_default.signature != for_an_hour.signature


@pytest.mark.parametrize("expires_in", [59, 3601, 0, -900])
async def test_a_signed_link_lasts_no_less_than_a_minute_and_no_more_than_an_hour(wiki: Wiki, expires_in):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    image = await add_image(wiki, page.id)

    with pytest.raises(InvalidExpiry) as refusal:
        await wiki.attachments.signed_link(wiki.hub_id, page.id, image.id, expires_in=expires_in)

    assert str(refusal.value) == "expires_in must be between 60 and 3600 seconds"


@pytest.mark.parametrize("content_type, data", [("application/pdf", PDF), ("text/plain", b"x")])
async def test_a_signed_link_is_made_for_an_image_only(wiki: Wiki, content_type, data):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "thing", content_type, data)

    with pytest.raises(NotAnImage):
        await wiki.attachments.signed_link(wiki.hub_id, page.id, added.id)

    # The bytes are still to be had by reading the attachment as a member of the hub.
    assert (await wiki.attachments.read(wiki.hub_id, page.id, added.id)).data == data


async def test_a_signed_link_fetches_nothing_once_any_part_of_it_is_changed(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    image = await add_image(wiki, page.id)
    other = await add_image(wiki, page.id)
    link = await wiki.attachments.signed_link(wiki.hub_id, page.id, image.id, expires_in=60)

    forged = [
        SignedLink(other.id, link.expires_at, link.signature),  # another attachment
        SignedLink(link.attachment_id, link.expires_at + 3600, link.signature),  # a later expiry
        SignedLink(link.attachment_id, link.expires_at, "0" * len(link.signature)),
        SignedLink(link.attachment_id, link.expires_at, ""),
        SignedLink(link.attachment_id, link.expires_at, "not hex, not ASCII: \u043f\u043e\u0434\u043f\u0438\u0441\u044c"),
    ]

    for forgery in forged:
        with pytest.raises(SignedLinkRefused):
            await wiki.attachments.read_signed(forgery)


async def test_a_signed_link_is_signed_with_the_key_the_attachments_were_given(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    image = await add_image(wiki, page.id)
    link = await wiki.attachments.signed_link(wiki.hub_id, page.id, image.id)
    with_another_key = Attachments(
        wiki.session,
        search_index=wiki.search_index,
        storage=wiki.storage,
        signing_key=b"another key",
        defer=wiki.deferred,
        now=wiki.clock.timestamp,
    )

    with pytest.raises(SignedLinkRefused):
        await with_another_key.read_signed(link)


async def test_a_signed_link_stops_working_the_moment_its_attachment_is_deleted(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    image = await add_image(wiki, page.id)
    path = image.storage_path
    link = await wiki.attachments.signed_link(wiki.hub_id, page.id, image.id)

    await wiki.attachments.delete(wiki.hub_id, page.id, image.id)

    # The bytes are still in storage, waiting to be erased; the link names the attachment, not them.
    assert wiki.storage.has(path)
    with pytest.raises(AttachmentNotFound):
        await wiki.attachments.read_signed(link)


async def test_reading_through_a_signed_link_is_refused_when_storage_cannot_give_the_bytes(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    image = await add_image(wiki, page.id)
    link = await wiki.attachments.signed_link(wiki.hub_id, page.id, image.id)
    wiki.storage.fail_downloads = True

    with pytest.raises(StorageFailed):
        await wiki.attachments.read_signed(link)


# ---------- read ----------


async def test_reading_is_refused_when_storage_cannot_give_the_bytes(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")
    wiki.storage.fail_downloads = True

    with pytest.raises(StorageFailed) as refusal:
        await wiki.attachments.read(wiki.hub_id, page.id, added.id)

    assert str(refusal.value) == "Failed to retrieve file from storage"


# ---------- an attachment belongs to one page ----------


@pytest.mark.parametrize("operation", ["signed_link", "read", "delete"])
async def test_an_attachment_is_found_only_on_its_own_page_in_its_own_hub(wiki: Wiki, operation):
    tea = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    coffee = await wiki.pages.create(wiki.hub_id, wiki.author, "Coffee")
    added = await add_image(wiki, tea.id)
    other_hub = await add_hub(wiki)
    operate = getattr(wiki.attachments, operation)

    with pytest.raises(AttachmentNotFound):
        await operate(wiki.hub_id, coffee.id, added.id)
    with pytest.raises(AttachmentNotFound):
        await operate(wiki.hub_id, tea.id, uuid.uuid4())
    with pytest.raises(PageNotFound):
        await operate(other_hub, tea.id, added.id)

    assert (await wiki.attachments.read(wiki.hub_id, tea.id, added.id)).data == PNG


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
