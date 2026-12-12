"""One size limit for every attachment type, and a limit on what a Word, Excel or PowerPoint file unpacks to (FR-07).

Both are wiki-wide settings a system administrator sets, 25 MB and 100 MB until
set. Every test uploads over HTTP as a hub administrator and looks at what comes
back; a test that changes a limit sets it over HTTP as a system administrator.
"""

import io
import zipfile

import pytest
from httpx import AsyncClient

from tests.api import add_first_system_administrator, add_user, auth_header, login, security_events
from tests.attachments import DOES_NOT_MATCH, NAME_NOT_VALID, NOT_ACCEPTED, PDF, PNG, refused, upload_place
from tests.hubs import hub_with_a_page
from tests.wiki_wide_settings import setting_set

MB = 1024 * 1024
LIMITS = "/admin/attachment-limits"


async def _limits(client, **values) -> None:
    await setting_set(client, LIMITS, **values)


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
    upload, listed = await upload_place(client)

    at_the_limit = await upload(name, _of_size(signature, 25 * MB))
    assert at_the_limit.status_code == 201, at_the_limit.text
    refused(await upload(name, _of_size(signature, 25 * MB + 1)), 413, too_large(25))

    assert [a["file_size"] for a in await listed()] == [25 * MB]


@pytest.mark.parametrize("limit, accepted, too_big", [(1, 1 * MB, 1 * MB + 1), (30, 26 * MB, 30 * MB + 1)])
async def test_the_limit_is_a_setting_and_the_sentence_names_it(
    client: AsyncClient, limit: int, accepted: int, too_big: int
):
    upload, listed = await upload_place(client)
    await _limits(client, largest_attachment_mb=limit)

    at_most = await upload("scan.pdf", _of_size(PDF, accepted))
    assert at_most.status_code == 201, at_most.text
    refused(await upload("pic.png", _of_size(PNG, too_big)), 413, too_large(limit))

    assert [a["file_size"] for a in await listed()] == [accepted]


@pytest.mark.parametrize("limit, declared_mb", [(None, 27), (1, 3)], ids=["25 MB by default", "1 MB set"])
async def test_a_request_declaring_more_than_the_limit_allows_is_refused_before_it_is_read(
    client: AsyncClient, limit: int | None, declared_mb: int
):
    """The limit, and 1 MB for the form around the file: a request that declares more is not looked into."""
    hub_id, page_id, token = await hub_with_a_page(client)
    if limit is not None:
        await _limits(client, largest_attachment_mb=limit)
    url = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    declared = {"Content-Length": str(declared_mb * MB)}

    async def send(headers: dict[str, str]):
        return await client.post(url, headers=headers | declared, files={"file": ("pic.png", PNG, "image/png")})

    refused(await send(auth_header(token)), 413, too_large(limit or 25))
    # Not even the sign-in is checked.
    refused(await send({}), 413, too_large(limit or 25))
    assert (await client.get(url, headers=auth_header(token))).json() == []


async def test_a_request_that_understates_its_length_gets_no_further_than_an_honest_one(
    client: AsyncClient,
):
    hub_id, page_id, token = await hub_with_a_page(client)
    await _limits(client, largest_attachment_mb=1)
    url = f"/hubs/{hub_id}/pages/{page_id}/attachments"

    understated = await client.post(
        url,
        headers=auth_header(token) | {"Content-Length": "1024"},
        files={"file": ("scan.pdf", _of_size(PDF, 3 * MB), "application/pdf")},
    )

    refused(understated, 413, too_large(1))
    assert (await client.get(url, headers=auth_header(token))).json() == []


# The default limit, for one kind; every kind meets the limit as a setting below.
@pytest.mark.parametrize("extension", ["docx"])
async def test_a_word_excel_or_powerpoint_file_that_unpacks_to_more_than_100_mb_is_refused(
    client: AsyncClient, extension: str
):
    upload, listed = await upload_place(client)
    data = _office_unpacking_to(OFFICE[extension], 100 * MB + 1)
    assert len(data) < 1 * MB

    refused(await upload(f"report.{extension}", data), 413, too_large_when_unpacked(100))
    assert await listed() == []


@pytest.mark.parametrize("extension", list(OFFICE))
async def test_the_limit_on_unpacked_size_is_a_setting_and_the_sentence_names_it(
    client: AsyncClient, extension: str
):
    upload, listed = await upload_place(client)
    await _limits(client, largest_unpacked_attachment_mb=2)

    at_most = await upload(f"report.{extension}", _office_unpacking_to(OFFICE[extension], 2 * MB))
    assert at_most.status_code == 201, at_most.text
    over = _office_unpacking_to(OFFICE[extension], 2 * MB + 1)
    refused(await upload(f"other.{extension}", over), 413, too_large_when_unpacked(2))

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
    client: AsyncClient, name: str, data: bytes, status_code: int, reason: str
):
    upload, _ = await upload_place(client)
    await _limits(client, largest_attachment_mb=1, largest_unpacked_attachment_mb=2)

    refused(await upload(name, data), status_code, reason)


async def _root(client) -> dict[str, str]:
    await add_first_system_administrator(client, "root@example.com")
    return auth_header(await login(client, "root@example.com"))


async def test_the_limits_are_25_and_100_mb_until_set_and_only_a_system_administrator_reads_and_sets_them(client):
    root = await _root(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))
    lowered = {"largest_attachment_mb": 10, "largest_unpacked_attachment_mb": 50}

    assert (await client.get(LIMITS, headers=root)).json() == {
        "largest_attachment_mb": 25,
        "largest_unpacked_attachment_mb": 100,
    }
    assert (await client.get(LIMITS, headers=boris)).status_code == 403
    assert (await client.put(LIMITS, json=lowered, headers=boris)).status_code == 403
    assert (await client.put(LIMITS, json=lowered)).status_code == 401

    changed = await client.put(LIMITS, json=lowered, headers=root)

    assert (changed.status_code, changed.json()) == (200, lowered)
    assert (await client.get(LIMITS, headers=root)).json() == lowered


@pytest.mark.parametrize(
    "largest, unpacked, sentence",
    [
        (0, 100, "The MB an attachment may have must be a whole number from 1 to 1024."),
        (1025, 100, "The MB an attachment may have must be a whole number from 1 to 1024."),
        (2.5, 100, "The MB an attachment may have must be a whole number from 1 to 1024."),
        (25, 0, "The MB an Office file may unpack to must be a whole number from 1 to 4096."),
        (25, 4097, "The MB an Office file may unpack to must be a whole number from 1 to 4096."),
        (25, None, "The MB an Office file may unpack to must be a whole number from 1 to 4096."),
    ],
)
async def test_a_limit_out_of_its_bounds_is_refused_naming_them(client, largest, unpacked, sentence):
    root = await _root(client)

    answer = await client.put(
        LIMITS, json={"largest_attachment_mb": largest, "largest_unpacked_attachment_mb": unpacked}, headers=root
    )

    assert (answer.status_code, answer.json()["detail"][0]["msg"]) == (422, sentence)
    assert (await client.get(LIMITS, headers=root)).json()["largest_attachment_mb"] == 25


async def test_setting_the_limits_is_a_security_event_naming_the_old_and_new_value_of_each_changed(client):
    root = await _root(client)

    await client.put(LIMITS, json={"largest_attachment_mb": 10, "largest_unpacked_attachment_mb": 100}, headers=root)

    [event] = await security_events(client, type="attachment_limits_set")
    assert (event["actor"]["email"], event["details"]) == (
        "root@example.com",
        {"largest_attachment_mb_before": 25, "largest_attachment_mb_after": 10},
    )


async def test_a_lower_limit_refuses_a_larger_new_upload_and_an_attachment_already_uploaded_still_downloads(
    client: AsyncClient,
):
    hub_id, page_id, token = await hub_with_a_page(client)
    url = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    big = _of_size(PDF, 2 * MB)
    kept = await client.post(url, headers=auth_header(token), files={"file": ("big.pdf", big, "application/pdf")})
    assert kept.status_code == 201, kept.text

    await _limits(client, largest_attachment_mb=1)

    again = await client.post(url, headers=auth_header(token), files={"file": ("other.pdf", big, "application/pdf")})
    refused(again, 413, too_large(1))
    downloaded = await client.get(f"{url}/{kept.json()['id']}/download", headers=auth_header(token))
    assert (downloaded.status_code, downloaded.content) == (200, big)
