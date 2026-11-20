"""One size limit for every attachment type, and a limit on what a Word, Excel or PowerPoint file unpacks to (FR-07).

Both are settings of the installation's configuration, 25 MB and 100 MB to
start with. Every test uploads over HTTP as a hub administrator and looks at
what comes back; a test that changes a setting changes it in the configuration
the running wiki reads.
"""

import io
import zipfile

import pytest
from httpx import AsyncClient

from course_work.config import get_settings
from tests.test_attachment_types import (  # noqa: F401  (client and fake_storage are fixtures)
    DOES_NOT_MATCH,
    NAME_NOT_VALID,
    NOT_ACCEPTED,
    PDF,
    PNG,
    _refused,
    _upload_place,
    client,
    fake_storage,
)
from tests.test_auth_hubs_pages import _setup_hub_with_page, auth_header

MB = 1024 * 1024


def too_large(megabytes: int) -> str:
    return f"This file is too large. The limit is {megabytes} MB."


def too_large_when_unpacked(megabytes: int) -> str:
    return f"This file is too large when unpacked. The limit is {megabytes} MB."


def _of_size(signature: bytes, size: int) -> bytes:
    return signature + b"\x00" * (size - len(signature))


def _office_unpacking_to(folder: str, size: int) -> bytes:
    """A Word, Excel or PowerPoint file whose archive declares members of `size` bytes in all.

    The members are zeros, compressed: the file itself is small.
    """
    small = {"[Content_Types].xml": b"<Types/>", f"{folder}main.xml": b"<root/>"}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in small.items():
            archive.writestr(name, data)
        archive.writestr(f"{folder}media/filler.bin", b"\x00" * (size - sum(map(len, small.values()))))
    return buffer.getvalue()


OFFICE = {"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}


@pytest.mark.parametrize("name, signature", [("pic.png", PNG), ("scan.pdf", PDF)], ids=["image", "document"])
async def test_one_limit_of_25_mb_holds_for_an_image_and_a_document_alike(
    client: AsyncClient, name: str, signature: bytes
):
    upload, listed = await _upload_place(client)

    at_the_limit = await upload(name, _of_size(signature, 25 * MB))
    assert at_the_limit.status_code == 201, at_the_limit.text
    _refused(await upload(name, _of_size(signature, 25 * MB + 1)), 413, too_large(25))

    assert [a["file_size"] for a in await listed()] == [25 * MB]


@pytest.mark.parametrize("limit, accepted, refused", [(1, 1 * MB, 1 * MB + 1), (30, 26 * MB, 30 * MB + 1)])
async def test_the_limit_is_a_setting_and_the_sentence_names_it(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, limit: int, accepted: int, refused: int
):
    monkeypatch.setattr(get_settings(), "largest_attachment_mb", limit)
    upload, listed = await _upload_place(client)

    at_most = await upload("scan.pdf", _of_size(PDF, accepted))
    assert at_most.status_code == 201, at_most.text
    _refused(await upload("pic.png", _of_size(PNG, refused)), 413, too_large(limit))

    assert [a["file_size"] for a in await listed()] == [accepted]


@pytest.mark.parametrize("limit, declared_mb", [(None, 27), (1, 3)], ids=["25 MB by default", "1 MB set"])
async def test_a_request_declaring_more_than_the_limit_allows_is_refused_before_it_is_read(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, limit: int | None, declared_mb: int
):
    """The limit, and 1 MB for the form around the file: a request that declares more is not looked into."""
    if limit is not None:
        monkeypatch.setattr(get_settings(), "largest_attachment_mb", limit)
    hub_id, page_id, token = await _setup_hub_with_page(client)
    url = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    declared = {"Content-Length": str(declared_mb * MB)}

    async def send(headers: dict[str, str]):
        return await client.post(url, headers=headers | declared, files={"file": ("pic.png", PNG, "image/png")})

    _refused(await send(auth_header(token)), 413, too_large(limit or 25))
    # Not even the sign-in is checked.
    _refused(await send({}), 413, too_large(limit or 25))
    assert (await client.get(url, headers=auth_header(token))).json() == []


async def test_a_request_that_understates_its_length_gets_no_further_than_an_honest_one(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(get_settings(), "largest_attachment_mb", 1)
    hub_id, page_id, token = await _setup_hub_with_page(client)
    url = f"/hubs/{hub_id}/pages/{page_id}/attachments"

    understated = await client.post(
        url,
        headers=auth_header(token) | {"Content-Length": "1024"},
        files={"file": ("scan.pdf", _of_size(PDF, 3 * MB), "application/pdf")},
    )

    _refused(understated, 413, too_large(1))
    assert (await client.get(url, headers=auth_header(token))).json() == []


# The default limit, for one kind; every kind meets the limit as a setting below.
@pytest.mark.parametrize("extension", ["docx"])
async def test_a_word_excel_or_powerpoint_file_that_unpacks_to_more_than_100_mb_is_refused(
    client: AsyncClient, extension: str
):
    upload, listed = await _upload_place(client)
    data = _office_unpacking_to(OFFICE[extension], 100 * MB + 1)
    assert len(data) < 1 * MB

    _refused(await upload(f"report.{extension}", data), 413, too_large_when_unpacked(100))
    assert await listed() == []


@pytest.mark.parametrize("extension", list(OFFICE))
async def test_the_limit_on_unpacked_size_is_a_setting_and_the_sentence_names_it(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, extension: str
):
    monkeypatch.setattr(get_settings(), "largest_unpacked_attachment_mb", 2)
    upload, listed = await _upload_place(client)

    at_most = await upload(f"report.{extension}", _office_unpacking_to(OFFICE[extension], 2 * MB))
    assert at_most.status_code == 201, at_most.text
    over = _office_unpacking_to(OFFICE[extension], 2 * MB + 1)
    _refused(await upload(f"other.{extension}", over), 413, too_large_when_unpacked(2))

    assert [a["filename"] for a in await listed()] == [f"report.{extension}"]


@pytest.mark.parametrize(
    "name, data, status_code, reason",
    [
        ("../scan.pdf", _of_size(PDF, 1 * MB + 1), 400, NAME_NOT_VALID),
        ("scan.svg", _of_size(PDF, 1 * MB + 1), 415, NOT_ACCEPTED),
        ("scan.pdf", _of_size(PNG, 1 * MB + 1), 413, too_large(1)),
        ("report.xlsx", _office_unpacking_to("word/", 3 * MB), 415, DOES_NOT_MATCH),
        ("report.docx", _office_unpacking_to("word/", 3 * MB), 413, too_large_when_unpacked(2)),
    ],
    ids=["name before size", "type before size", "size before content", "content before unpacked size", "unpacked size"],
)
async def test_a_file_gets_one_reason_name_type_size_content_and_unpacked_size_in_that_order(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, name: str, data: bytes, status_code: int, reason: str
):
    monkeypatch.setattr(get_settings(), "largest_attachment_mb", 1)
    monkeypatch.setattr(get_settings(), "largest_unpacked_attachment_mb", 2)
    upload, _ = await _upload_place(client)

    _refused(await upload(name, data), status_code, reason)
