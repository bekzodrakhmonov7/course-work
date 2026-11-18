"""Attachments, tested through the interface: add, of_page, read, delete.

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

from course_work.models import Attachment, AttachmentVersion, Page
from course_work.schemas import AttachmentPublic
from course_work.services.attachments import (
    AttachmentNotFound,
    Attachments,
    ContentMismatch,
    PageNotFound,
    StorageFailed,
    TooLarge,
    UnsupportedType,
)
from tests.fakes import FakeStorageService
from tests.wiki import Wiki, add_hub, add_user, warnings_naming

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

    # The hub, the page and the attachment version.
    hub_part, page_part, version_part = added.storage_path.split("/")
    assert (hub_part, page_part) == (str(wiki.hub_id), str(page.id))
    assert str(uuid.UUID(version_part)) == version_part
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
        version_count=1,
        current_version_number=1,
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


# ---------- read ----------


async def add_image(wiki: Wiki, page_id: uuid.UUID):
    return await wiki.attachments.add(wiki.hub_id, page_id, wiki.author, "pic.png", "image/png", PNG)


async def test_reading_gives_the_bytes_with_the_name_and_type_to_hand_them_over_under(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    image = await add_image(wiki, page.id)

    download = await wiki.attachments.read(wiki.hub_id, page.id, image.id)

    assert (download.filename, download.content_type, download.data) == ("pic.png", "image/png", PNG)


async def test_reading_is_refused_when_storage_cannot_give_the_bytes(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "a.txt", "text/plain", b"x")
    wiki.storage.fail_downloads = True

    with pytest.raises(StorageFailed) as refusal:
        await wiki.attachments.read(wiki.hub_id, page.id, added.id)

    assert str(refusal.value) == "Failed to retrieve file from storage"


# ---------- an attachment belongs to one page ----------


@pytest.mark.parametrize("operation", ["read", "delete"])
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


# ---------- attachment versions ----------


async def add_version(wiki: Wiki, attachment_id: uuid.UUID, data: bytes, uploader) -> None:
    """Give the attachment a further version, current, as uploading its name again will.

    Written straight to the database: no operation adds a version yet.
    """
    async with wiki.sessions() as session:
        attachment = await session.get(Attachment, attachment_id)
        page = await session.get(Page, attachment.page_id)
        version = AttachmentVersion(
            attachment_id=attachment_id,
            version_number=attachment.version_count + 1,
            content_type=attachment.content_type,
            file_size=len(data),
            storage_path=f"{page.hub_id}/{page.id}/{uuid.uuid4()}",
            created_by_id=uploader.id,
        )
        await wiki.storage.upload_file(version.storage_path, data)
        session.add(version)
        await session.flush()
        attachment.current_version_id = version.id
        await session.commit()


async def test_the_versions_of_an_attachment_are_listed_newest_first_and_each_is_read_with_its_own_bytes(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "notes.txt", "text/plain", b"oolong")
    reviser = await add_user(wiki, "reviser@example.com")
    await add_version(wiki, added.id, b"sencha!", reviser)

    listed = await wiki.attachments.versions(wiki.hub_id, page.id, added.id)
    [attachment] = await wiki.attachments.of_page(wiki.hub_id, page.id)

    assert [(v.version_number, v.file_size, v.uploaded_by_name, v.is_current) for v in listed] == [
        (2, 7, "reviser", True),
        (1, 6, "Author", False),
    ]
    assert (attachment.version_count, attachment.current_version_number, attachment.file_size) == (2, 2, 7)
    assert (await wiki.attachments.read(wiki.hub_id, page.id, added.id)).data == b"sencha!"
    first = await wiki.attachments.read_version(wiki.hub_id, page.id, added.id, 1)
    assert (first.filename, first.data) == ("notes (version 1).txt", b"oolong")
    assert (await wiki.attachments.read_version(wiki.hub_id, page.id, added.id, 2)).data == b"sencha!"


async def test_deleting_an_attachment_takes_every_version_with_its_bytes_and_passages(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "notes.txt", "text/plain", b"oolong")
    await add_version(wiki, added.id, b"sencha", wiki.author)
    await wiki.search_index.sync_attachment(added.id)
    assert await wiki.found("sencha") == ["sencha"]

    await wiki.attachments.delete(wiki.hub_id, page.id, added.id)

    # The passages go with the rows, before the deferred work runs.
    assert await wiki.search_index.search("sencha", [wiki.hub_id]) == []
    with pytest.raises(AttachmentNotFound):
        await wiki.attachments.read_version(wiki.hub_id, page.id, added.id, 1)
    await wiki.deferred.run()
    assert wiki.storage.paths == []


async def test_deleting_a_page_erases_the_bytes_of_every_version_of_its_attachments(wiki: Wiki):
    page = await wiki.pages.create(wiki.hub_id, wiki.author, "Tea")
    added = await wiki.attachments.add(wiki.hub_id, page.id, wiki.author, "notes.txt", "text/plain", b"oolong")
    await add_version(wiki, added.id, b"sencha", wiki.author)

    await wiki.pages.delete(wiki.hub_id, page.id)
    await wiki.deferred.run()

    assert wiki.storage.paths == []
