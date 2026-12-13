"""The attachment type is told by the file name's extension and checked against the content (FR-07).

Every test uploads over HTTP as an editor and looks at what comes back. The
Content-Type an upload declares plays no part: the extension says what the
file is, and the bytes must be what the extension says.
"""


import pytest
from httpx import AsyncClient

from tests.attachments import (
    ACCEPTED,
    DOCX,
    DOES_NOT_MATCH,
    GIF,
    JPEG,
    NAME_NOT_VALID,
    NOT_ACCEPTED,
    PNG,
    PPTX,
    XLSX,
    refused,
    upload_place,
)


@pytest.mark.parametrize("declared", ["", "image/png"])
async def test_a_markdown_file_is_accepted_as_markdown_whatever_content_type_the_upload_declares(
    client: AsyncClient, declared: str
):
    upload, _ = await upload_place(client)

    uploaded = await upload("notes.md", b"# Tea\n\nOolong and sencha.", declared)

    assert uploaded.status_code == 201, uploaded.text
    assert (uploaded.json()["filename"], uploaded.json()["content_type"]) == ("notes.md", "text/markdown")


@pytest.mark.parametrize("extension", list(ACCEPTED))
async def test_every_accepted_extension_is_accepted_with_matching_content_and_kept_under_the_type_it_tells(
    client: AsyncClient, extension: str
):
    upload, listed = await upload_place(client)
    data, content_type = ACCEPTED[extension]

    # The upload declares a type that is wrong for every one of them.
    uploaded = await upload(f"Tea.{extension.upper()}", data, "text/html")

    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["content_type"] == content_type
    assert uploaded.json()["file_size"] == len(data)
    assert [a["content_type"] for a in await listed()] == [content_type]


@pytest.mark.parametrize(
    "name, data, declared",
    [
        ("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>', "image/svg+xml"),
        ("page.html", b"<html><script>alert(1)</script></html>", "text/html"),
        ("page.htm", b"<html></html>", "text/plain"),
        ("feed.xml", b'<?xml version="1.0"?><feed/>', "text/plain"),
        ("setup.exe", b"MZ" + b"\x00" * 100, "application/pdf"),
        ("photos.zip", DOCX, "application/zip"),
    ],
)
async def test_an_extension_that_tells_no_accepted_type_is_refused_whatever_the_content(
    client: AsyncClient, name: str, data: bytes, declared: str
):
    upload, listed = await upload_place(client)

    refused(await upload(name, data, declared), 415, NOT_ACCEPTED)
    assert await listed() == []


@pytest.mark.parametrize(
    "extension", ["pdf", "docx", "doc", "xlsx", "pptx", "rtf", "png", "jpg", "jpeg", "gif", "webp"]
)
async def test_a_file_named_as_a_binary_type_without_its_content_is_refused(client: AsyncClient, extension: str):
    upload, listed = await upload_place(client)
    declared = ACCEPTED[extension][1]
    a_program = b"MZ\x90\x00" + b"\x00" * 600

    refused(await upload(f"tea.{extension}", b"plain text, no signature at all", declared), 415, DOES_NOT_MATCH)
    refused(await upload(f"tea.{extension}", a_program, declared), 415, DOES_NOT_MATCH)
    assert await listed() == []


@pytest.mark.parametrize(
    "name, data",
    [
        ("sheet.xlsx", DOCX),
        ("slides.pptx", XLSX),
        ("letter.docx", PPTX),
        ("letter.docx", b"PK\x03\x04 not really an archive"),
        ("scan.pdf", PNG),
        ("pic.png", JPEG),
        ("pic.jpg", GIF),
        ("letter.doc", DOCX),
    ],
)
async def test_a_file_whose_content_is_of_another_accepted_type_than_its_name_says_is_refused(
    client: AsyncClient, name: str, data: bytes
):
    upload, listed = await upload_place(client)

    refused(await upload(name, data), 415, DOES_NOT_MATCH)
    assert await listed() == []


@pytest.mark.parametrize(
    "data",
    [
        b"<!DOCTYPE html><html><body><script>alert(1)</script></body></html>",
        b"\n  <html><body>tea</body></html>",
        b"<script>alert(document.cookie)</script>",
        b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
        "Улун".encode("cp1251"),
        b"oolong\xff\xfe sencha",
        b"oolong\x00sencha",
        PNG,
    ],
    ids=["html", "html after whitespace", "script", "svg as xml", "svg", "not utf-8", "broken utf-8", "nul byte", "png"],
)
async def test_a_file_named_as_text_that_holds_markup_or_is_not_utf_8_text_is_refused(client: AsyncClient, data: bytes):
    upload, listed = await upload_place(client)

    refused(await upload("notes.txt", data, "text/plain"), 415, DOES_NOT_MATCH)
    assert await listed() == []


@pytest.mark.parametrize("name", ["tea.csv", "tea.json", "tea.yaml"])
async def test_csv_json_and_yaml_that_open_as_markup_are_refused_as_plain_text_is(client: AsyncClient, name: str):
    upload, listed = await upload_place(client)

    refused(await upload(name, b"<html><body>tea</body></html>"), 415, DOES_NOT_MATCH)
    assert await listed() == []


@pytest.mark.parametrize(
    "data",
    [
        b'<p align="center">\n  <img src="logo.png">\n</p>\n\n# Tea',
        b"<div>\n\n# Tea\n\n</div>",
        b"<!-- generated -->\n# Tea",
        b"<a name=\"top\"></a>\n# Tea",
    ],
    ids=["centred paragraph", "div", "comment", "anchor"],
)
async def test_a_markdown_file_that_opens_with_html_is_accepted(client: AsyncClient, data: bytes):
    upload, listed = await upload_place(client)

    uploaded = await upload("README.md", data)

    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["content_type"] == "text/markdown"
    assert len(await listed()) == 1


@pytest.mark.parametrize(
    "name, data",
    [
        ("notes.txt", "\ufeffУлун и сенча.".encode()),
        ("tea.csv", "\ufefftea,origin\noolong,Taiwan\n".encode()),
        ("broken.json", b'{"tea": "oolong",'),
        ("broken.yaml", b"tea: [oolong\n  - : :"),
        ("notes.md", b"Tea is < coffee, and 3 > 2."),
        ("notes.txt", b""),
    ],
    ids=["bom", "bom csv", "json not well-formed", "yaml not well-formed", "angle brackets", "empty"],
)
async def test_text_is_accepted_with_a_byte_order_mark_and_json_and_yaml_are_not_parsed(
    client: AsyncClient, name: str, data: bytes
):
    upload, _ = await upload_place(client)

    uploaded = await upload(name, data)

    assert uploaded.status_code == 201, uploaded.text


@pytest.mark.parametrize(
    "name",
    [
        "   ",
        "notes",
        "notes.",
        ".txt",
        "x" * 252 + ".txt",
        "../notes.txt",
        "tea/notes.txt",
        "tea\\notes.txt",
        "tab\there.txt",
        "bell\x07.txt",
        "next line\x85.txt",
    ],
    ids=[
        "empty after trimming", "no extension", "empty extension", "nothing before the extension",
        "256 characters", "parent directory", "slash", "backslash", "tab", "control character",
        "c1 control character",
    ],
)
async def test_a_file_name_that_is_not_valid_is_refused_and_never_cleaned(client: AsyncClient, name: str):
    upload, listed = await upload_place(client)

    refused(await upload(name, b"oolong"), 400, NAME_NOT_VALID)
    assert await listed() == []


@pytest.mark.parametrize(
    "given, kept",
    [
        ("  notes.txt \t", "notes.txt"),
        ("x" * 251 + ".txt", "x" * 251 + ".txt"),
        ('CON: what? "tea" <1>.txt', 'CON: what? "tea" <1>.txt'),
        ("50%2Foff.txt", "50%2Foff.txt"),
        ("отчёт за май.txt", "отчёт за май.txt"),
    ],
    ids=["trimmed", "255 characters", "punctuation", "percent sign", "cyrillic and spaces"],
)
async def test_a_valid_file_name_is_kept_as_given_once_trimmed(client: AsyncClient, given: str, kept: str):
    upload, listed = await upload_place(client)

    uploaded = await upload(given, b"oolong")

    assert uploaded.status_code == 201, uploaded.text
    assert [a["filename"] for a in await listed()] == [kept]


@pytest.mark.parametrize(
    "name, data, status_code, reason",
    [
        ("../logo.svg", b"<svg/>", 400, NAME_NOT_VALID),
        ("tea\\pic.png", b"no signature", 400, NAME_NOT_VALID),
        ("logo.svg", PNG, 415, NOT_ACCEPTED),
        ("page.html", b"<html></html>", 415, NOT_ACCEPTED),
    ],
    ids=["name before type", "name before content", "type, whatever the content", "type before content"],
)
async def test_a_file_gets_one_reason_the_name_judged_before_the_type_and_the_type_before_the_content(
    client: AsyncClient, name: str, data: bytes, status_code: int, reason: str
):
    upload, _ = await upload_place(client)

    refused(await upload(name, data), status_code, reason)
